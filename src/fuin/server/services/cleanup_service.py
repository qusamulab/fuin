"""On-startup cleanup of stale packed APKs and job records."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from fuin.server.config import get_server_settings
from fuin.server.database.repositories import AppRepository, JobRepository
from fuin.server.services.app_service import delete_apps

log = logging.getLogger(__name__)


def cleanup_old_records(engine) -> int:
    """Expire app and job rows in one transaction, then remove unused files."""
    days = get_server_settings().cleanup_older_than_days
    if days == 0:
        return 0

    cutoff = datetime.now(UTC) - timedelta(days=days)
    with Session(engine) as session:
        apps = AppRepository(session)
        expired = apps.older_than(cutoff)
        JobRepository(session).delete_older_than(cutoff)
        delete_apps(apps, expired)

    if expired:
        log.info("cleanup: deleted %d old packed apps", len(expired))
    return len(expired)


def fail_stranded_jobs(engine) -> int:
    """Fail jobs left running by a previous process. Returns the row count."""
    with Session(engine) as session:
        stranded = JobRepository(session).fail_unfinished("server restarted while packing")
        session.commit()

    if stranded:
        log.warning("marked %d job(s) as failed: no worker survived the restart", stranded)
    return stranded
