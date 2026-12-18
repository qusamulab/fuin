import shutil
import sys
from datetime import datetime

import pytest
from sqlalchemy.orm import Session

from fuin.server.database import App, BuildAnnotation
from fuin.server.deps import get_engine
from fuin.server.services import retrace_service
from tests.fixtures import make_axml, make_minimal_apk


@pytest.fixture
def builds(client, tmp_path):
    shared = tmp_path / "common.apk"
    shared.write_bytes(b"12345")
    with Session(get_engine()) as session:
        for app_id, package, year, size in [
            ("before", "com.example.test", 2023, 100),
            ("after", "com.example.test", 2024, 125),
            ("other", "org.other", 2025, 120),
        ]:
            session.add(
                App(
                    app_id=app_id,
                    package_name=package,
                    apk_signature="signature",
                    created_at=datetime(year, 1, 1),
                    packed_apk_path=str(shared if app_id != "other" else tmp_path / "missing.apk"),
                    analysis={
                        "file_size_bytes": size,
                        "target_sdk": 34,
                        "permissions": ["CAMERA"] if app_id == "after" else ["MIC"],
                    },
                )
            )
        session.commit()
    return client


@pytest.mark.parametrize(
    ("method", "route"),
    [
        ("GET", "/apps/storage"),
        ("GET", "/apps/a/compare?base_id=b"),
        ("PATCH", "/apps/a"),
        ("POST", "/apps/a/retrace"),
    ],
)
def test_build_routes_require_auth(public_client, method, route):
    assert public_client.request(method, route).status_code == 401


def test_partial_edit_search_favorites_and_deletion(builds):
    url = "/apps/before"
    result = builds.patch(
        url, json={"tags": [" Release ", "Release", "QA"], "note": "試験 100%"}
    ).json()
    assert result["tags"] == ["Release", "QA"]
    assert result["favorite"] is False
    assert builds.patch(url, json={"favorite": True}).json()["note"] == "試験 100%"
    assert builds.get("/apps?q=release&favorites=true&limit=1").json()[0]["app_id"] == "before"
    assert builds.get("/apps", params={"q": "試験 100%"}).headers["X-Total-Count"] == "1"
    assert builds.get("/apps", params={"q": "100_"}).json() == []
    assert builds.patch(url, json={"tags": [], "note": ""}).json()["favorite"] is True
    assert builds.get("/apps?q=release").json() == []
    assert builds.delete(url).status_code == 200
    with Session(get_engine()) as session:
        assert session.get(BuildAnnotation, "before") is None


@pytest.mark.parametrize(
    "data",
    [
        {"tags": [" "]},
        {"tags": ["a,b"]},
        {"tags": ["x" * 41]},
        {"tags": ["x"] * 21},
        {"note": "x" * 2001},
        {"favorite": None},
        {"analysis": {}},
    ],
)
def test_invalid_annotations(builds, data):
    assert builds.patch("/apps/before", json=data).status_code == 422


def test_compare_and_invalid_pairs(builds):
    url = "/apps/after/compare"
    diff = builds.get(url, params={"base_id": "before"}).json()
    assert diff["size_delta_percent"] == 25
    assert diff["fields"]["file_size_bytes"] == {"before": 100, "after": 125}
    assert diff["permissions"] == {"added": ["CAMERA"], "removed": ["MIC"]}
    assert builds.get(url + "?base_id=missing").status_code == 404
    assert builds.get(url + "?base_id=other").status_code == 422
    assert builds.get(url + "?base_id=after").status_code == 422


def test_storage_uses_real_unique_file_sizes_and_tracks_replacements(builds):
    def upload(content):
        assert builds.post(
            "/apps/before/mapping/upload", files={"file": ("mapping.txt", content)}
        ).is_success

    upload(b"first")
    upload(b"123")
    info = builds.get("/apps/storage").json()
    assert info == {
        "apks": {"files": 1, "missing": 1, "bytes": 5},
        "mappings": {"files": 1, "missing": 0, "bytes": 3},
        "builds": 3,
        "total_bytes": 8,
        "cleanup_days": 30,
    }
    builds.delete("/apps/before")
    assert builds.get("/apps/storage").json()["total_bytes"] == 5


def test_release_preview_uses_latest_matching_package_and_does_not_save(builds, monkeypatch):
    from fuin.server.routers import pack

    monkeypatch.setattr(pack, "check_signature", lambda _: ("pass", "Verified"))
    monkeypatch.setenv("FUIN_KEYSTORE_PATH", "")
    apk = make_minimal_apk(manifest=make_axml(debuggable=True, min_sdk=23, target_sdk=33))
    files = {"file": ("example.apk", apk)}
    assert "release" not in builds.post("/analyze", files=files).json()
    report = builds.post("/analyze", files=files, data={"check_release": "true"}).json()["release"]
    assert report["base_id"] == "after"
    assert report["errors"] == 2
    assert report["warnings"] == 2
    assert builds.get("/apps/storage").json()["builds"] == 3


TRACE = "java.lang.RuntimeException: oops\n    at a.b(SourceFile:2)"
MAPPING = b"com.shop.Cart -> a:\n    1:3:void checkout():40:42 -> b\n"


def test_retrace_requires_trace_mapping_and_tool(builds, monkeypatch):
    url = "/apps/before/retrace"
    for value in ("  ", "A" * 65537):
        assert builds.post(url, json={"stack_trace": value}).status_code == 422
    assert builds.post(url, json={"stack_trace": TRACE}).status_code == 404
    builds.post("/apps/before/mapping/upload", files={"file": ("mapping.txt", MAPPING)})
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert builds.post(url, json={"stack_trace": TRACE}).status_code == 503


@pytest.mark.parametrize(
    ("program", "status"),
    [
        ("print(sys.stdin.read())", 200),
        ("import time; time.sleep(20)", 504),
        ("print('x' * 1000000)", 413),
        ("sys.exit(1)", 422),
    ],
)
def test_retrace_uses_stdin_and_limits_output_and_time(builds, monkeypatch, program, status):
    command = [sys.executable, "-c", "import sys; " + program]
    monkeypatch.setattr(retrace_service, "_command", lambda: command)
    monkeypatch.setattr(retrace_service, "MAX_OUTPUT_BYTES", 1024)
    monkeypatch.setattr(retrace_service, "TIMEOUT_SECONDS", 1)
    builds.post("/apps/before/mapping/upload", files={"file": ("mapping.txt", MAPPING)})
    result = builds.post("/apps/before/retrace", json={"stack_trace": TRACE})
    assert result.status_code == status
    if status == 200:
        assert result.headers["cache-control"] == "no-store"
        assert result.json()["stack_trace"].strip() == TRACE


@pytest.mark.skipif(not shutil.which("retrace"), reason="Android command-line tools unavailable")
def test_retrace_real_mapping(builds):
    builds.post("/apps/before/mapping/upload", files={"file": ("mapping.txt", MAPPING)})
    response = builds.post("/apps/before/retrace", json={"stack_trace": TRACE})
    assert "com.shop.Cart.checkout(Cart.java:41)" in response.json()["stack_trace"]
