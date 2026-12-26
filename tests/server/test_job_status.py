from sqlalchemy.orm import Session

from fuin.server import deps
from fuin.server.database.repositories import JobRepository
from fuin.server.services.cleanup_service import fail_stranded_jobs


def test_job_status_not_found(client):
    resp = client.get("/jobs/nonexistent-job-id")
    assert resp.status_code == 404


def test_jobs_stranded_by_a_restart_are_failed_at_startup(client):
    """The in-memory store does not survive a restart; the rows do."""
    engine = deps.get_engine()
    with Session(engine) as session:
        JobRepository(session).create("orphan-job", status="running")
        session.commit()

    assert fail_stranded_jobs(engine) == 1

    resp = client.get("/jobs/orphan-job")
    assert resp.status_code == 200
    assert resp.json()["status"] == "error"


def test_job_stream_requires_auth(public_client):
    assert public_client.get("/jobs/unknown/stream").status_code == 401


def test_job_stream_requires_known_job(client):
    assert client.get("/jobs/unknown/stream").status_code == 404
