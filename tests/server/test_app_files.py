from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from fuin.server.database import App
from fuin.server.deps import get_engine
from fuin.server.services.cleanup_service import cleanup_old_records


@pytest.fixture
def stored_app(client, tmp_path):
    apk = tmp_path / "build.apk"
    apk.write_bytes(b"build content")
    mapping = tmp_path / "old_mapping.txt"
    mapping.write_bytes(b"old mapping")
    with Session(get_engine()) as session:
        session.add(
            App(
                app_id="build",
                package_name="org.example",
                apk_signature="abcdef",
                packed_apk_path=str(apk),
                mapping_path=str(mapping),
                created_at=datetime(2001, 1, 1),
            )
        )
        session.commit()
    return apk, mapping


def test_replace_mapping_and_delete(client, stored_app):
    apk, old = stored_app
    resp = client.post("/apps/build/mapping/upload", files={"file": ("mapping.txt", b"new")})
    assert resp.json() == {"status": "uploaded", "app_id": "build", "size_bytes": 3}
    assert not old.exists()
    assert client.get("/apps/build/mapping").content == b"new"
    assert client.get("/apps").json()[0]["has_mapping"] is True
    with Session(get_engine()) as session:
        mapping = Path(session.get(App, "build").mapping_path)
    assert client.delete("/apps/build").status_code == 200
    assert client.get("/apps").json() == []
    assert not apk.exists()
    assert not mapping.exists()


def test_mapping_limit_preserves_previous_file(client, stored_app, monkeypatch):
    monkeypatch.setenv("FUIN_MAX_MAPPING_MB", "1")
    content = b"a" * (1024 * 1024)
    url = "/apps/build/mapping/upload"
    assert client.post(url, files={"file": ("exact.txt", content)}).status_code == 200
    assert client.post(url, files={"file": ("large.txt", content + b"!")}).status_code == 413
    assert client.get("/apps/build/mapping").content == content


@pytest.mark.parametrize("operation", ["delete", "cleanup", "upload"])
def test_failed_commit_preserves_files(client, stored_app, monkeypatch, operation, tmp_path):
    apk, old = stored_app

    def fail_commit(self):
        raise RuntimeError("commit failed")

    monkeypatch.setattr(Session, "commit", fail_commit)

    def execute():
        if operation == "upload":
            client.post("/apps/build/mapping/upload", files={"file": ("mapping.txt", b"new")})
        elif operation == "cleanup":
            cleanup_old_records(get_engine())
        else:
            client.delete("/apps/build")

    with pytest.raises(RuntimeError, match="commit failed"):
        execute()
    assert apk.read_bytes() == b"build content"
    assert old.read_bytes() == b"old mapping"
    assert not list((tmp_path / "packed" / "mappings").glob("*"))
    assert client.get("/apps/build/mapping").content == b"old mapping"


def test_expiration_preserves_apk_referenced_by_another_app(client, stored_app):
    apk, old = stored_app
    with Session(get_engine()) as session:
        session.add(
            App(
                app_id="latest",
                package_name="org.example",
                apk_signature="abcdef",
                packed_apk_path=str(apk),
            )
        )
        session.commit()
    assert cleanup_old_records(get_engine()) == 1
    assert not old.exists()
    assert client.get("/apps/latest/download").content == b"build content"
    assert client.delete("/apps/latest").status_code == 200
    assert not apk.exists()


def test_negative_retention_cannot_delete_all_history(monkeypatch, stored_app):
    monkeypatch.setenv("FUIN_CLEANUP_DAYS", "-1")
    with pytest.raises(RuntimeError, match="FUIN_CLEANUP_DAYS"):
        cleanup_old_records(get_engine())
    assert all(path.exists() for path in stored_app)


@pytest.mark.parametrize("operation", ["replace", "delete"])
def test_concurrent_mapping_change_wins_over_stale_request(client, stored_app, tmp_path, operation):
    from io import BytesIO

    from fuin.server.database.repositories import AppChangedError, AppRepository
    from fuin.server.services.app_service import delete_apps, save_mapping

    with Session(get_engine()) as session:
        apps = AppRepository(session)
        stale = apps.get("build")
        url = "/apps/build/mapping/upload"
        assert client.post(url, files={"file": ("mapping.txt", b"latest")}).status_code == 200
        if operation == "replace":
            with pytest.raises(AppChangedError):
                save_mapping(apps, stale, BytesIO(b"stale"), tmp_path / "stale")
            assert not list((tmp_path / "stale").iterdir())
        else:
            with pytest.raises(AppChangedError):
                delete_apps(apps, [stale])
    assert client.get("/apps/build/mapping").content == b"latest"
    assert client.get("/apps/build/download").status_code == 200


def test_missing_mapping_on_disk(client, stored_app):
    _, mapping = stored_app
    mapping.unlink()
    assert client.get("/apps").json()[0]["has_mapping"] is False
    assert client.get("/apps/build/mapping").status_code == 404
    assert client.delete("/apps/build").status_code == 200


def test_cleanup_can_be_disabled(stored_app, monkeypatch):
    monkeypatch.setenv("FUIN_CLEANUP_DAYS", "0")
    assert cleanup_old_records(get_engine()) == 0
    assert all(path.exists() for path in stored_app)


def test_delete_retains_job_history_and_removes_webhooks(client, stored_app):
    from fuin.server.database import AppWebhook, JobRecord

    with Session(get_engine()) as session:
        session.add(AppWebhook(app_id="build", url="https://example.org/notify"))
        session.add(JobRecord(job_id="completed", status="done", app_id="build"))
        session.commit()
    assert client.delete("/apps/build").status_code == 200
    with Session(get_engine()) as session:
        assert session.get(JobRecord, "completed").app_id is None
        assert session.query(AppWebhook).count() == 0
