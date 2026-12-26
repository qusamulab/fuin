"""Storage for packed APKs, job history and per-app webhooks (SQLite by default)."""

from fuin.server.database.engine import init_db, make_engine
from fuin.server.database.models import (
    App,
    AppWebhook,
    Base,
    BuildAnnotation,
    BuildInventory,
    BuildPreset,
    BuildRelease,
    DownloadLink,
    JobRecord,
    LaunchResult,
)

__all__ = [
    "App",
    "AppWebhook",
    "Base",
    "BuildAnnotation",
    "BuildInventory",
    "BuildPreset",
    "BuildRelease",
    "DownloadLink",
    "JobRecord",
    "LaunchResult",
    "init_db",
    "make_engine",
]
