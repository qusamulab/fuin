"""Low-level ZIP helpers shared by the repack and signing steps."""

import hashlib
import io
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def rewrite_zip(source: str, destination: str) -> Iterator[tuple[zipfile.ZipFile, zipfile.ZipFile]]:
    """Open ``source`` for reading alongside a new archive for ``destination``.

    The new archive is built in memory and only written once the block succeeds,
    so the two paths may be the same and a failure leaves the destination alone.
    """
    buf = io.BytesIO()
    with (
        zipfile.ZipFile(source, "r") as zin,
        zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout,
    ):
        yield zin, zout
    Path(destination).write_bytes(buf.getvalue())


def copy_zip_entries(
    zin: zipfile.ZipFile,
    zout: zipfile.ZipFile,
    *,
    skip: Callable[[str], bool] | None = None,
    replace: dict[str, bytes] | None = None,
) -> None:
    """Copy every entry from ``zin`` to ``zout``, dropping those ``skip`` selects.

    Entries named in ``replace`` are written with the supplied contents instead
    of the original, keeping their position in the archive. Entry metadata is
    preserved by passing the original ``ZipInfo`` through.

    Members are read through their ``ZipInfo``, not their name: an archive may
    legitimately hold two entries with the same name, and ``ZipFile.read(name)``
    resolves every one of them to the last.
    """
    for item in zin.infolist():
        if skip is not None and skip(item.filename):
            continue
        if replace is not None and item.filename in replace:
            zout.writestr(item, replace[item.filename])
        else:
            with zin.open(item) as src:
                zout.writestr(item, src.read())


def sha256_file(path: str) -> str:
    """Streaming SHA-256 of a file, as hex."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
