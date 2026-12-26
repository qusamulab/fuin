"""Compare two builds of the same package."""

BUILD_FIELDS = (
    "version_name",
    "version_code",
    "file_size_bytes",
    "dex_count",
    "min_sdk",
    "target_sdk",
    "activities",
    "services",
    "receivers",
    "providers",
)


def compare_builds(before: dict, after: dict) -> dict:
    """Preserve unknown values in historical snapshots instead of treating them as zero."""
    changes = {key: {"before": before.get(key), "after": after.get(key)} for key in BUILD_FIELDS}
    old, new = before.get("file_size_bytes"), after.get("file_size_bytes")
    delta = new - old if new is not None and old is not None else None
    permissions = None
    if before.get("permissions") is not None and after.get("permissions") is not None:
        prior, current = set(before["permissions"]), set(after["permissions"])
        permissions = {"added": sorted(current - prior), "removed": sorted(prior - current)}
    return {
        "fields": changes,
        "size_delta_bytes": delta,
        "size_delta_percent": round(100 * delta / old, 2) if old and delta is not None else None,
        "permissions": permissions,
    }
