import io
import zipfile
from datetime import datetime
from urllib.parse import urlsplit

import pytest
from sqlalchemy.orm import Session

from fuin.apk import get_apk_info, sha256_file
from fuin.reporting.inventory import inventory
from fuin.server.database import App, BuildInventory, DownloadLink
from fuin.server.deps import get_engine
from fuin.server.routers import pack
from fuin.server.services import release_service, webhook_service
from fuin.server.services.cleanup_service import cleanup_old_records
from tests.fixtures import make_axml, make_minimal_apk


@pytest.fixture
def catalog(client, tmp_path, monkeypatch):
    monkeypatch.delenv("FUIN_EXPECTED_CERT_SHA256", raising=False)
    monkeypatch.setattr(pack, "check_signature", lambda _: ("pass", "OK"))

    def sign(path, expected):
        cert = "aa" * 32
        if expected and cert != expected:
            return ("error", "Wrong signer"), None
        return ("pass", "Verified"), cert

    monkeypatch.setattr(release_service, "verify_signers", sign)
    with Session(get_engine()) as db:
        for code in (1, 2, 3):
            path = tmp_path / f"{code}.apk"
            path.write_bytes(
                make_minimal_apk(
                    manifest=make_axml(min_sdk=24, target_sdk=35, version_code=code),
                    extra_files={
                        f"assets/file{code}": b"data",
                        "lib/arm64-v8a/libtest.so": b"native",
                    },
                )
            )
            info = get_apk_info(str(path))
            db.add(
                App(
                    app_id=str(code),
                    package_name=info["package_name"],
                    packed_apk_path=str(path),
                    apk_signature=sha256_file(str(path)),
                    analysis=info,
                    created_at=datetime(2010 + code, 1, 1),
                    inventory=BuildInventory(data=inventory(str(path), info)),
                )
            )
        db.commit()
    return client


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("PUT", "/apps/a/release"),
        ("GET", "/apps/a/checks"),
        ("PUT", "/apps/a/smoke-test"),
        ("GET", "/apps/a/history"),
        ("GET", "/apps/a/size"),
        ("GET", "/apps/a/sbom"),
        ("POST", "/apps/a/share"),
        ("DELETE", "/apps/a/share"),
        ("GET", "/presets/org.demo"),
        ("PUT", "/presets/org.demo"),
        ("DELETE", "/presets/org.demo"),
    ],
)
def test_private_operations_are_authenticated(public_client, method, path):
    assert public_client.request(method, path).status_code == 401


def test_channels_keep_released_outputs_and_mapping_and_compare_against_production(
    catalog, monkeypatch
):
    events = []
    monkeypatch.setattr(webhook_service, "fire", lambda urls, payload: events.append(payload))

    def move(build, stage, base=None):
        return catalog.put(f"/apps/{build}/release", json={"channel": stage, "base_id": base})

    assert move(1, "qa").json()["stage"] == "qa"
    assert move(1, "staging").json()["stage"] == "staging"
    assert not events
    first = move(1, "production")
    assert first.json()["published_at"]
    assert move(1, "production").is_success
    assert move(1, "qa").status_code == 409
    assert catalog.delete("/apps/1").status_code == 409
    assert len(events) == 1
    assert events[0]["event"] == "release.production"
    assert (
        "Production"
        in webhook_service.notification("https://hooks.slack.com/services/t", events[0])["text"]
    )
    assert catalog.post(
        "/apps/1/mapping/upload", files={"file": ("mapping.txt", b"mapping")}
    ).is_success
    assert move(3, "qa").is_success
    apk = make_minimal_apk(manifest=make_axml(min_sdk=24, target_sdk=35, version_code=4))
    preview = catalog.post(
        "/analyze", files={"file": ("new.apk", apk)}, data={"check_release": "true"}
    ).json()
    assert preview["release"]["base_id"] == "1"
    assert preview["release"]["baseline"] == "Production"
    assert preview["sizes"]["changes"]
    assert preview["sbom"]["bomFormat"] == "CycloneDX"
    checks = catalog.get("/apps/2/checks").json()
    assert checks["expected_certificate"] == "aa" * 32
    assert move(2, "production", "stale").status_code == 409
    assert move(2, "production", checks["base_id"]).is_success
    assert move(1, "production", "2").status_code == 422
    assert len(events) == 2
    assert [a["app_id"] for a in catalog.get("/apps?stage=archived").json()] == ["1"]
    assert [a["app_id"] for a in catalog.get("/apps?stage=production").json()] == ["2"]
    assert cleanup_old_records(get_engine()) == 1
    assert catalog.get("/apps/1/mapping").content == b"mapping"
    assert catalog.get("/apps/1/download").is_success
    assert catalog.get("/apps/2/download").is_success
    assert catalog.get("/apps/3/download").status_code == 404


def test_promotion_rechecks_bytes_and_signer(catalog, tmp_path, monkeypatch):
    assert catalog.get("/apps/2/checks").json()["errors"] == 0
    monkeypatch.setenv("FUIN_EXPECTED_CERT_SHA256", "ff" * 32)
    assert catalog.put("/apps/2/release", json={"channel": "production"}).status_code == 422
    (tmp_path / "2.apk").write_bytes(b"changed")
    assert catalog.put("/apps/2/release", json={"channel": "production"}).status_code == 409
    assert catalog.get("/apps?stage=production").json() == []


def test_reports_and_preset_schema(catalog):
    assert catalog.get("/apps/1/sbom").json()["components"][0]["name"] == "libtest.so"
    assert "files" not in catalog.get("/apps").json()[0]["analysis"]
    history = catalog.get("/apps/3/history?limit=2").json()
    assert [item["version_code"] for item in history] == [2, 3]
    assert history[0]["permissions"] == 0
    assert catalog.get("/apps/3/history?limit=201").status_code == 422
    assert catalog.get("/apps/1/size").json()["changes"] is None
    report = catalog.get("/apps/2/compare?base_id=1").json()["sizes"]
    changes = {e["name"]: e["delta_bytes"] for e in report["changes"]}
    assert changes["assets/file1"] < 0
    assert changes["assets/file2"] > 0
    url = "/presets/com.example.test"
    assert catalog.put(url, json={"webhook_url": "private"}).status_code == 422
    assert catalog.put(
        url, json={"encrypt_native": False, "exclude_files": ["assets/file1"]}
    ).is_success
    assert catalog.get(url).json()["exclude_files"] == ["assets/file1"]
    assert catalog.get("/presets/com.example.other").json() is None
    assert catalog.delete(url).is_success
    assert catalog.get(url).json() is None


def test_qr_revocation_replacement_expiry_and_scope(catalog, monkeypatch, tmp_path):
    monkeypatch.setenv("FUIN_PUBLIC_URL", "https://app.example.org/")
    url = "/apps/1/share"

    def create():
        response = catalog.post(url, json={"minutes": 15})
        assert response.headers["cache-control"] == "no-store"
        data = response.json()
        assert data["qr"].startswith("data:image/png;base64,")
        assert data["url"].startswith("https://app.example.org/share#")
        token = urlsplit(data["url"]).fragment
        with Session(get_engine()) as db:
            assert db.get(DownloadLink, "1").digest != token
        return token

    def fetch(token):
        return catalog.post("/share/download", headers={"X-API-Key": ""}, data={"token": token})

    for invalid in (0, 10081):
        assert catalog.post(url, json={"minutes": invalid}).status_code == 422
    first = create()
    assert fetch(first).content == (tmp_path / "1.apk").read_bytes()
    assert catalog.get("/apps/1/mapping", headers={"X-API-Key": first}).status_code == 401
    second = create()
    assert fetch(first).status_code == 404
    assert catalog.delete(url).is_success
    assert fetch(second).status_code == 404
    third = create()
    with Session(get_engine()) as db:
        db.get(DownloadLink, "1").expires_at = datetime(2000, 1, 1)
        db.commit()
    assert fetch(third).status_code == 404
    final = create()
    assert catalog.delete("/apps/1").is_success
    assert fetch(final).status_code == 404


def test_bundle_is_read_only_and_never_compared_with_apks(client, monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("base/dex/classes.dex", b"data")
    files = {"file": ("demo.aab", buf.getvalue())}
    monkeypatch.setattr(
        pack,
        "bundle_info",
        lambda _: {
            "package_name": "org.demo",
            "min_sdk": 24,
            "target_sdk": 35,
            "debuggable": False,
        },
    )
    monkeypatch.setattr(pack, "check_signature", lambda _: ("pass", "Verified"))
    result = client.post("/analyze", files=files, data={"check_release": "true"}).json()
    assert result["sizes"]["categories"]["DEX"] == 4
    assert result["release"]["errors"] == 0
    assert client.post("/pack", files=files).status_code == 400
    assert client.get("/apps").json() == []


def test_launch_report_must_match_output_and_failure_blocks_release(catalog):
    endpoint = "/apps/1/smoke-test"
    result = {"sha256": "00" * 32, "status": "fail", "observed_seconds": 5}
    assert catalog.put(endpoint, json=result).status_code == 409
    result["sha256"] = catalog.get("/apps?q=com.example").json()[-1]["apk_signature"]
    assert catalog.put(endpoint, json=result).is_success
    assert catalog.get("/apps/1/checks").json()["errors"] == 1
    assert catalog.put("/apps/1/release", json={"channel": "production"}).status_code == 422
    assert catalog.put(endpoint, json={**result, "status": "pass", "launch_ms": 300}).is_success
    assert catalog.get("/apps/1/checks").json()["errors"] == 0
    assert catalog.put("/apps/1/release", json={"channel": "production"}).is_success
