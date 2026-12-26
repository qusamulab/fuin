"""Measure files still referenced by build history, independent of search filters."""

from pathlib import Path

from fuin.server.database.repositories import AppRepository


def storage_usage(apps: AppRepository) -> dict:
    apks: set[str] = set()
    mappings: set[str] = set()
    builds = 0
    for apk, mapping in apps.storage_paths():
        builds += 1
        if apk:
            apks.add(apk)
        if mapping:
            mappings.add(mapping)

    def measure(paths: set[str]) -> dict:
        count = size = 0
        for path in paths:
            try:
                size += Path(path).stat().st_size
                count += 1
            except OSError:
                continue
        return {"files": count, "bytes": size, "missing": len(paths) - count}

    packed, mapped = measure(apks), measure(mappings)
    return {
        "builds": builds,
        "apks": packed,
        "mappings": mapped,
        "total_bytes": packed["bytes"] + mapped["bytes"],
    }
