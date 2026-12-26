"""Release policy: the read-only checks a build must pass."""

from fuin.release.comparison import compare_builds


def _check(name: str, status: str, message: str) -> dict:
    return {"name": name, "status": status, "message": message}


def _debugging_check(current: dict) -> dict:
    debuggable = current.get("debuggable")
    if debuggable is None:
        return _check(
            "Debugging", "error", "Cannot determine android:debuggable from the manifest."
        )
    if debuggable:
        return _check("Debugging", "error", "android:debuggable is enabled.")
    return _check("Debugging", "pass", "Debugging disabled.")


def _version_check(current: dict, old: dict, *, required: bool) -> dict | None:
    """None when there is no version requirement and nothing to compare with."""
    before, after = old.get("version_code"), current.get("version_code")
    if required and not after:
        return _check("Version code", "error", "Missing positive version code.")
    if before is None:
        return None
    if after is None or after <= before:
        return _check(
            "Version code",
            "error" if required else "warning",
            f"Expected a version code greater than {before}.",
        )
    return _check("Version code", "pass", f"Increased from {before} to {after}.")


def _sdk_check(current: dict, old: dict, min_target_sdk: int | None) -> dict:
    minimum, target = current.get("min_sdk"), current.get("target_sdk")
    old_minimum, old_target = old.get("min_sdk"), old.get("target_sdk")
    status, note = "pass", ""
    if not target or (minimum is not None and minimum > target):
        status, note = "error", " Check the SDK declarations."
    elif min_target_sdk and target < min_target_sdk:
        status, note = "error", f" Target API {min_target_sdk} or later required."
    elif target < (old_target or 0):
        status, note = "warning", f" Target dropped from API {old_target}."
    elif minimum is None:
        status = "warning"
    elif old_minimum and minimum > old_minimum:
        status, note = "warning", f" Minimum increased from API {old_minimum}."

    def level(value: int | None) -> int | str:
        return "unknown" if value is None else value

    return _check("SDK", status, f"Min API {level(minimum)}, target API {level(target)}.{note}")


def _permissions_check(permissions: dict | None) -> dict:
    if permissions is None:
        return _check("Permissions", "skipped", "No previous permission list available.")
    if permissions["added"]:
        return _check(
            "Permissions", "warning", "Review additions: " + ", ".join(permissions["added"])
        )
    return _check("Permissions", "pass", "No new permissions.")


def _size_check(name: str, diff: dict, max_growth: int) -> dict:
    growth = diff["size_delta_percent"]
    if growth is None:
        return _check(name, "skipped", "No previous size available.")
    # Compare exact byte counts: the reported percentage is rounded.
    before = diff["fields"]["file_size_bytes"]["before"]
    over = 100 * diff["size_delta_bytes"] > max_growth * before
    return _check(name, "warning" if over else "pass", f"{growth:+g}% (limit +{max_growth}%).")


def release_check(
    current: dict,
    signature: tuple[str, str],
    baseline: dict | None = None,
    *,
    min_target_sdk: int | None = None,
    max_growth: int = 10,
    temporary_signing: bool | None = None,
    require_version: bool = False,
) -> dict:
    old = baseline or {}
    diff = compare_builds(old, current)

    checks = [_check("Signature", *signature)]
    if temporary_signing:
        checks.append(
            _check("Output signing", "error", "The server will use a temporary debug keystore.")
        )
    checks.append(_debugging_check(current))
    if version := _version_check(current, old, required=require_version):
        checks.append(version)
    checks += [
        _sdk_check(current, old, min_target_sdk),
        _permissions_check(diff["permissions"]),
        _size_check("AAB size" if "modules" in current else "APK size", diff, max_growth),
    ]
    return {
        "package_name": current.get("package_name"),
        "checks": checks,
        "errors": sum(c["status"] == "error" for c in checks),
        "warnings": sum(c["status"] == "warning" for c in checks),
    }
