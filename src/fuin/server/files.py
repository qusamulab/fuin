"""Temporary uploads and cleanup of stored files."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

log = logging.getLogger(__name__)


def try_unlink(path: str) -> None:
    """Best-effort cleanup after a transaction has finished."""
    try:
        Path(path).unlink(missing_ok=True)
    except OSError as exc:
        log.warning("could not delete %s: %s", path, exc)


def existing_file(path: str | None) -> str | None:
    """``path`` if it still points at a file. Rows can outlive what they reference."""
    return path if path and Path(path).is_file() else None


@contextmanager
def temporary_apk(content: bytes, *, bundle: bool = False) -> Iterator[str]:
    """Keep an uploaded APK on disk only for the duration of its processing."""
    with TemporaryDirectory(prefix="fuin-upload-") as directory:
        path = Path(directory) / ("input.aab" if bundle else "input.apk")
        path.write_bytes(content)
        yield str(path)
