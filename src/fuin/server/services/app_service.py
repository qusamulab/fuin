"""Coordinate packed-app database writes with the files they reference."""

import shutil
from collections.abc import Sequence
from contextlib import ExitStack
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO

from fuin.server.database import App
from fuin.server.files import try_unlink
from fuin.server.repositories import AppRepository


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
