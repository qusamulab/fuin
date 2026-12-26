"""Coordinate packed-app database writes with the files they reference."""

import shutil
from collections.abc import Sequence
from contextlib import ExitStack
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO, cast

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from fuin.server.database import App, BuildAnnotation
from fuin.server.database.repositories import AppChangedError, AppRepository
from fuin.server.database.timestamps import to_iso_utc
from fuin.server.files import existing_file, try_unlink
from fuin.server.schemas import AppInfo, BuildDetails, Stage


def save_mapping(apps: AppRepository, app: App, source: BinaryIO, directory: Path) -> None:
    """Publish a complete mapping by committing its new path, then retire the old one."""
    directory.mkdir(parents=True, exist_ok=True)
    previous = app.mapping_path
    with ExitStack() as rollback:
        with NamedTemporaryFile(
            dir=directory, prefix="mapping-", suffix=".txt", delete=False
        ) as target:
            rollback.callback(try_unlink, target.name)
            shutil.copyfileobj(source, target)
        apps.set_mapping_path(app, target.name)
        apps.session.commit()
        rollback.pop_all()
    if previous:
        try_unlink(previous)


def delete_apps(apps: AppRepository, entries: Sequence[App]) -> None:
    """Commit the pending deletions before touching any files, including during cleanup."""
    apks = {entry.packed_apk_path for entry in entries if entry.packed_apk_path}
    mappings = {entry.mapping_path for entry in entries if entry.mapping_path}
    for entry in entries:
        apps.delete(entry)
    unused = apps.unreferenced_apks(apks)
    apps.session.commit()
    for path in unused | mappings:
        try_unlink(path)


def app_info(app: App) -> AppInfo:
    annotation = app.annotation
    release = app.release
    return AppInfo(
        launch_passed=app.launch.passed if app.launch else None,
        stage=cast(Stage, (release.channel or "archived") if release else "development"),
        published_at=to_iso_utc(release.published_at) if release and release.published_at else None,
        app_id=app.app_id,
        package_name=app.package_name,
        apk_signature=app.apk_signature,
        analysis=app.analysis,
        has_mapping=existing_file(app.mapping_path) is not None,
        created_at=app.created_at.isoformat() if app.created_at else None,
        tags=annotation.tags.split(",") if annotation and annotation.tags else [],
        note=annotation.note if annotation else "",
        favorite=annotation.favorite if annotation else False,
    )


def edit_build(entry: App, apps: AppRepository, details: BuildDetails) -> AppInfo:
    """Update only supplied fields and return the snapshot from this transaction."""
    if not entry.annotation:
        entry.annotation = BuildAnnotation()
    annotation = entry.annotation
    supplied = details.model_fields_set
    if "tags" in supplied:
        annotation.tags = ",".join(details.tags)
    if "note" in supplied:
        annotation.note = details.note
    if "favorite" in supplied:
        annotation.favorite = details.favorite
    try:
        apps.session.flush()
        result = app_info(entry)
        apps.session.commit()
    except (IntegrityError, StaleDataError) as exc:
        raise AppChangedError from exc
    return result
