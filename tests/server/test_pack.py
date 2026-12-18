import io
import json
import os
import time
import zipfile

import pytest

from fuin.server import jobs
from tests.fixtures import make_minimal_apk


def test_pack_requires_auth(public_client):
    resp = public_client.post(
        "/pack", files={"file": ("test.apk", b"PK\x03\x04", "application/octet-stream")}
    )
    assert resp.status_code == 401


def test_pack_rejects_non_apk(client):
    resp = client.post(
        "/pack",
        files={"file": ("test.txt", b"not an apk", "text/plain")},
    )
    assert resp.status_code == 400


def test_pack_rejects_invalid_zip(client):
    resp = client.post(
        "/pack",
        files={"file": ("test.apk", b"not a zip", "application/octet-stream")},
    )
    assert resp.status_code == 400


def test_pack_returns_job_id(client):
    apk_bytes = make_minimal_apk()
    resp = client.post(
        "/pack",
        files={"file": ("test.apk", apk_bytes, "application/vnd.android.package-archive")},
    )
    assert resp.status_code == 200
    assert "job_id" in resp.json()


@pytest.mark.parametrize("route", ["/pack", "/analyze"])
def test_upload_limit_is_enforced_on_every_upload_route(client, monkeypatch, route):
    """/analyze had no limit at all, and /pack only checked after buffering."""
    monkeypatch.setenv("FUIN_MAX_UPLOAD_MB", "1")
    # Incompressible, so the upload really is over the limit on the wire.
    oversized = make_minimal_apk(dex_content=os.urandom(2 * 1024 * 1024))

    resp = client.post(
        route,
        files={"file": ("big.apk", oversized, "application/vnd.android.package-archive")},
    )

    assert resp.status_code == 413


def test_pack_job_runs_to_completion_and_persists_the_app(client):
    resp = client.post(
        "/pack",
        files={"file": ("test.apk", make_minimal_apk(), "application/octet-stream")},
    )
    job_id = resp.json()["job_id"]

    status = _await_terminal(client, job_id)
    assert status["status"] == "done", status

    listed = client.get("/apps").json()
    assert len(listed) == 1
    assert listed[0]["package_name"] == "com.example.test"

    download = client.get(f"/apps/{listed[0]['app_id']}/download")
    assert download.status_code == 200
    assert download.content.startswith(b"PK\x03\x04")

    stream = client.get(f"/jobs/{job_id}/stream")
    assert stream.status_code == 200
    assert stream.headers["cache-control"] == "no-cache"
    assert stream.headers["x-accel-buffering"] == "no"
    events = [json.loads(line.removeprefix("data: ")) for line in stream.text.splitlines() if line]
    assert events == [{"status": "done", "step": "done", "pct": 100, "result": status["result"]}]
    assert status["step"] == "done"
    assert status["pct"] == 100


def test_pack_job_records_an_error_for_an_apk_without_dex(client):
    resp = client.post(
        "/pack",
        files={"file": ("test.apk", _apk_without_dex(), "application/octet-stream")},
    )

    status = _await_terminal(client, resp.json()["job_id"])

    assert status["status"] == "error"
    assert "classes.dex" in status["error"]


def test_job_error_does_not_leak_server_paths(client, monkeypatch):
    """`str(exc)` on an OSError carries temp and keystore paths to the client."""
    import fuin.server.services.pack_service as pack_service

    def boom(*args, **kwargs):
        raise OSError("/srv/secret/keystore.p12: Permission denied")

    monkeypatch.setattr(pack_service, "analyze_apk", boom)

    resp = client.post(
        "/pack",
        files={"file": ("test.apk", make_minimal_apk(), "application/octet-stream")},
    )
    status = _await_terminal(client, resp.json()["job_id"])

    assert status["status"] == "error"
    assert "/srv/secret" not in status["error"]
    assert "OSError" in status["error"]


def test_pack_failure_resets_progress_in_memory_and_database(client, monkeypatch):
    import fuin.server.services.pack_service as pack_service

    def fail_pipeline(*args, progress, **kwargs):
        progress("signing", 85)
        raise ValueError("Signing failed")

    monkeypatch.setattr(pack_service, "run_pipeline", fail_pipeline)
    response = client.post(
        "/pack",
        files={"file": ("test.apk", make_minimal_apk(), "application/octet-stream")},
    )
    job_id = response.json()["job_id"]
    status = _await_terminal(client, job_id)
    assert status["status"] == "error"
    assert status["step"] == "error"
    assert status["pct"] == 0
    assert status["error"] == "Signing failed"

    jobs.reset_jobs()
    persisted = client.get(f"/jobs/{job_id}").json()
    assert persisted == status


def test_analyze_form_options_match_cli_selection(client):
    apk_bytes = make_minimal_apk(
        extra_files={
            "lib/arm64-v8a/libtest.so": b"library",
            "assets/keep.json": b"keep",
            "assets/encrypt.json": b"encrypt",
        }
    )

    response = client.post(
        "/analyze",
        files={"file": ("test.apk", apk_bytes, "application/octet-stream")},
        data={"encrypt_native": "false", "exclude_files": " assets/keep.json, ,"},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["native_libs"] == {"files": [], "total_size": 0}
    assert [entry["name"] for entry in result["assets"]["files"]] == ["assets/encrypt.json"]
    assert result["summary"]["total_files"] == 2
    assert 0 <= result["summary"]["coverage_percent"] <= 100


@pytest.mark.parametrize("explicit", [False, True])
def test_pack_form_preserves_selection_and_protection_options(client, monkeypatch, explicit):
    monkeypatch.setenv("FUIN_ROOT_DETECTION", "true")
    monkeypatch.setenv("FUIN_EMULATOR_DETECTION", "true")
    data = {
        "app_class": "com.example.MyApp",
        "encrypt_native": "false",
        "exclude_files": " assets/keep.json, ,",
    }
    if explicit:
        monkeypatch.setenv("FUIN_ENCRYPT_STRINGS", "true")
        data.update(root_detection="false", emulator_detection="false", encrypt_strings="false")
    response = client.post(
        "/pack",
        files={
            "file": (
                "test.apk",
                make_minimal_apk(
                    extra_files={
                        "lib/arm64-v8a/libtest.so": b"library",
                        "assets/keep.json": b"keep",
                        "assets/encrypt.json": b"encrypt",
                    }
                ),
                "application/octet-stream",
            )
        },
        data=data,
    )
    assert response.status_code == 200
    status = _await_terminal(client, response.json()["job_id"])
    assert status["status"] == "done", status

    app_id = status["result"]["app_id"]
    download = client.get(f"/apps/{app_id}/download")
    assert download.status_code == 200
    with zipfile.ZipFile(io.BytesIO(download.content)) as packed:
        assert packed.read("lib/arm64-v8a/libtest.so") == b"library"
        assert packed.read("assets/keep.json") == b"keep"
        assert "assets/encrypt.json" not in packed.namelist()
        assert json.loads(packed.read("assets/res_map.json")).keys() == {"assets/encrypt.json"}
        assert packed.read("assets/original_app_class.txt") == b"com.example.MyApp"
        if explicit:
            assert "assets/security_policy.json" not in packed.namelist()
            assert "assets/string_key.bin" not in packed.namelist()
        else:
            assert json.loads(packed.read("assets/security_policy.json")) == {
                "root_detection": True,
                "emulator_detection": True,
            }


def _apk_without_dex() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("AndroidManifest.xml", b"<manifest/>")
    return buf.getvalue()


def _await_terminal(client, job_id: str, timeout: float = 60.0) -> dict:
    """Poll until the background job reaches a terminal state."""
    deadline = time.monotonic() + timeout
    payload: dict = {}
    while time.monotonic() < deadline:
        payload = client.get(f"/jobs/{job_id}").json()
        if payload.get("status") in ("done", "error"):
            return payload
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} never finished: {payload}")


def test_chat_webhooks_are_delivered_but_not_stored(client, monkeypatch):
    from threading import Event

    from sqlalchemy.orm import Session

    from fuin.server.database import AppWebhook
    from fuin.server.deps import get_engine
    from fuin.server.services import webhook_service

    generic = "https://example.com/pack"
    slack = "https://hooks.slack.com/services/T/B/test-token"
    discord = "https://discord.com/api/webhooks/42/test-token"
    fired = Event()
    delivered = []

    def notify(urls, payload):
        delivered.extend(urls)
        fired.set()

    monkeypatch.setattr(webhook_service, "_resolves_to_a_public_address", lambda host: True)
    monkeypatch.setattr(webhook_service, "fire", notify)
    monkeypatch.setenv("FUIN_WEBHOOK_URL", f"{slack},{generic}")
    response = client.post(
        "/pack",
        files={"file": ("example.apk", make_minimal_apk())},
        data={"webhook_url": f"{slack},{discord}"},
    )
    status = _await_terminal(client, response.json()["job_id"])
    assert status["status"] == "done"
    assert fired.wait(3)
    assert delivered == [slack, discord, generic]
    assert "test-token" not in json.dumps(status)
    with Session(get_engine()) as session:
        assert [entry.url for entry in session.query(AppWebhook)] == [generic]
