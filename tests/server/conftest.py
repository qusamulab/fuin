"""HTTP clients with an isolated database, file store and job queue per test."""

import pytest
from fastapi.testclient import TestClient

from fuin.server import deps, jobs
from fuin.server.main import app

API_KEY = "test-key"


@pytest.fixture
def public_client(tmp_path, monkeypatch):
    monkeypatch.setenv("FUIN_API_KEY", API_KEY)
    monkeypatch.setenv("FUIN_PACKED_DIR", str(tmp_path / "packed"))
    monkeypatch.setenv("FUIN_DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("FUIN_WEBHOOK_URL", "")
    monkeypatch.setenv("FUIN_CLEANUP_DAYS", "30")
    deps.reset_engine()
    jobs.reset_jobs()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        deps.reset_engine()
        jobs.reset_jobs()


@pytest.fixture
def client(public_client):
    public_client.headers["X-API-Key"] = API_KEY
    return public_client
