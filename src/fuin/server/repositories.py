"""ORM queries for apps and jobs. Callers own the transaction and file I/O."""

from collections.abc import Sequence
from datetime import UTC, datetime
from itertools import batched

from sqlalchemy import Result, or_, select
from sqlalchemy.orm import Query, Session, contains_eager, load_only

from fuin.server.database import App, AppWebhook, BuildAnnotation, BuildRelease, JobRecord


class AppChangedError(Exception):
    """Another request replaced the mapping or removed this app."""


class AppRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, app_id: str) -> App | None:
        return self.session.get(App, app_id)

    def list_newest_first(
        self,
        *,
        search: str = "",
        limit: int | None = None,
        offset: int = 0,
        favorites: bool = False,
        stage: str | None = None,
    ) -> tuple[list[App], int]:
        """Return a stable page and the number of matches before pagination."""
        query = (
            self.session.query(App)
            .outerjoin(App.annotation)
            .outerjoin(App.release)
            .outerjoin(App.launch)
            .options(
                contains_eager(App.annotation),
                contains_eager(App.release),
                contains_eager(App.launch),
            )
        )
        if stage == "development":
            query = query.filter(BuildRelease.app_id.is_(None))
        elif stage == "archived":
            query = query.filter(BuildRelease.app_id.is_not(None), BuildRelease.channel.is_(None))
        elif stage:
            query = query.filter(BuildRelease.channel == stage)
        if favorites:
            query = query.filter(BuildAnnotation.favorite.is_(True))
        if term := search.strip():
            query = query.filter(
                or_(
                    App.package_name.icontains(term, autoescape=True),
                    App.app_id.icontains(term, autoescape=True),
                    App.apk_signature.icontains(term, autoescape=True),
                    BuildAnnotation.tags.icontains(term, autoescape=True),
                    BuildAnnotation.note.icontains(term, autoescape=True),
                )
            )
        # SQLite timestamps can be identical for several uploads in one second.
        page = query.order_by(App.created_at.desc(), App.app_id.desc())
        if limit is None and offset == 0:
            rows = page.all()
            return rows, len(rows)
        return page.offset(offset).limit(limit).all(), query.count()

    def active(self, package: str, channel: str = "production") -> App | None:
        return (
            self.session.query(App)
            .join(App.release)
            .options(contains_eager(App.release))
            .filter(App.package_name == package, BuildRelease.channel == channel)
            .one_or_none()
        )

    def history(self, package: str, limit: int) -> list[App]:
        return (
            self.session.query(App)
            .filter(App.package_name == package)
            .order_by(App.created_at.desc(), App.app_id.desc())
            .limit(limit)
            .all()[::-1]
        )

    def latest(self, package: str) -> App | None:
        if not package or package == "unknown":
            return None
        return (
            self.session.query(App)
            .filter(App.package_name == package)
            .order_by(App.created_at.desc(), App.app_id.desc())
            .first()
        )

    def add(self, app: App, webhook_urls: list[str] | None = None) -> App:
        """Insert an app and its webhook rows. Flushes to populate ``app_id``."""
        self.session.add(app)
        self.session.flush()
        for url in webhook_urls or []:
            self.session.add(AppWebhook(app_id=app.app_id, url=url))
        return app

    def storage_paths(self) -> Result[str | None, str | None]:
        """Read paths without materializing the analysis for every build."""
        return self.session.execute(select(App.packed_apk_path, App.mapping_path))

    def older_than(self, cutoff: datetime) -> Sequence[App]:
        # Cleanup only needs the primary key and paths, even for large analysis reports.
        expired = (
            select(App)
            .where(
                App.created_at < cutoff, ~App.release.has(BuildRelease.published_at.is_not(None))
            )
            .options(load_only(App.app_id, App.packed_apk_path, App.mapping_path))
        )
        return self.session.scalars(expired).all()

    def _unchanged(self, app: App) -> Query[App]:
        # Compare the old path as part of the write, so concurrent edits cannot
        # silently overwrite a mapping or leave a newly uploaded file orphaned.
        return self.session.query(App).filter(
            App.app_id == app.app_id, App.mapping_path == app.mapping_path
        )

    def set_mapping_path(self, app: App, path: str) -> None:
        if not self._unchanged(app).update({App.mapping_path: path}):
            raise AppChangedError

    def delete(self, app: App) -> None:
        if (
            not self._unchanged(app)
            .filter(~App.release.has(BuildRelease.channel == "production"))
            .delete(synchronize_session=False)
        ):
            raise AppChangedError

    def unreferenced_apks(self, paths: set[str]) -> set[str]:
        """Packed files are named by digest and may be shared between rows."""
        unused = paths.copy()
        for batch in batched(paths, 500, strict=False):
            used = select(App.packed_apk_path).where(App.packed_apk_path.in_(batch))
            unused.difference_update(self.session.scalars(used))
        return unused


class JobRepository:
    """Reads and writes for the durable job records behind the in-memory store."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, job_id: str) -> JobRecord | None:
        return self.session.get(JobRecord, job_id)

    def create(self, job_id: str, status: str = "pending") -> JobRecord:
        record = JobRecord(job_id=job_id, status=status)
        self.session.add(record)
        return record

    def update(self, job_id: str, **fields) -> None:
        record = self.get(job_id)
        if record is None:
            return
        for key, value in fields.items():
            setattr(record, key, value)

    def delete_older_than(self, cutoff: datetime) -> int:
        return self.session.query(JobRecord).filter(JobRecord.created_at < cutoff).delete()

    def fail_unfinished(self, reason: str) -> int:
        """Mark every still-running job as failed. Returns the row count.

        The in-memory job store does not survive a restart, so rows left at
        "running" describe work nothing is doing — and ``GET /jobs/{id}``
        reports them as in progress forever.
        """
        stranded = (
            self.session.query(JobRecord).filter(JobRecord.status.in_(("pending", "running"))).all()
        )
        for record in stranded:
            record.status = "error"
            record.error = reason
            record.finished_at = datetime.now(UTC)
        return len(stranded)
