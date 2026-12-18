"""Compare like-for-like APK snapshots and run read-only release checks."""

import re
from pathlib import Path

from fuin.apk.tools import find_build_tool, run_tool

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


def check_signature(path: str) -> tuple[str, str]:
    """Verify the APK and flag the standard Android and fuin debug certificate names."""
    tool = find_build_tool("apksigner")
    if not tool:
        return "error", "Signature unverified. Install Android build-tools (apksigner)."
    try:
        result = run_tool(
            [tool, "verify", "--print-certs", str(Path(path).resolve())],
            check=False,
            timeout=45,
        )
    except OSError, RuntimeError, UnicodeError:
        return "error", "Could not run apksigner. Check the Java installation."
    if result.returncode:
        return "error", "Signature verification failed. Check the APK with apksigner verify."
    signers = re.findall(r"^Signer #\d+ certificate DN:\s*(.+)$", result.stdout, re.MULTILINE)
    if not signers:
        return "error", "Could not read the signing certificate."
    if any(
        re.search(r"(?:^|,)\s*CN\s*=\s*(Android|Fuin) Debug\s*(?:,|$)", dn, re.I) for dn in signers
    ):
        return "error", "Signed with a debug certificate."
    return "pass", "Signature verified. No standard debug certificate detected."


def release_check(
    current: dict,
    signature: tuple[str, str],
    baseline: dict | None = None,
    *,
    min_target_sdk: int | None = None,
    max_growth: int = 10,
    temporary_signing: bool | None = None,
) -> dict:
    checks = []

    def add(name: str, status: str, message: str) -> None:
        checks.append({"name": name, "status": status, "message": message})

    add("Signature", *signature)
    if temporary_signing:
        add("Output signing", "error", "The server will use a temporary debug keystore.")
    if current.get("debuggable") is None:
        add("Debugging", "error", "Cannot determine android:debuggable from the manifest.")
    elif current["debuggable"]:
        add("Debugging", "error", "android:debuggable is enabled.")
    else:
        add("Debugging", "pass", "Debugging disabled.")

    old = baseline or {}
    minimum, target = current.get("min_sdk"), current.get("target_sdk")
    sdk = f"Min API {minimum if minimum is not None else 'unknown'}, target API {target if target is not None else 'unknown'}."
    if not target or (minimum is not None and minimum > target):
        add("SDK", "error", sdk + " Check the SDK declarations.")
    elif min_target_sdk and target < min_target_sdk:
        add("SDK", "error", sdk + f" Target API {min_target_sdk} or later required.")
    elif target < (old.get("target_sdk") or 0):
        add("SDK", "warning", sdk + f" Target dropped from API {old['target_sdk']}.")
    elif minimum is None:
        add("SDK", "warning", sdk)
    elif old.get("min_sdk") and minimum > old["min_sdk"]:
        add("SDK", "warning", sdk + f" Minimum increased from API {old['min_sdk']}.")
    else:
        add("SDK", "pass", sdk)

    diff = compare_builds(old, current)
    permissions = diff["permissions"]
    if permissions is None:
        add("Permissions", "skipped", "No previous permission list available.")
    elif permissions["added"]:
        add("Permissions", "warning", "Review additions: " + ", ".join(permissions["added"]))
    else:
        add("Permissions", "pass", "No new permissions.")

    growth = diff["size_delta_percent"]
    if growth is None:
        add("APK size", "skipped", "No previous size available.")
    else:
        over = 100 * diff["size_delta_bytes"] > max_growth * old["file_size_bytes"]
        add("APK size", "warning" if over else "pass", f"{growth:+g}% (limit +{max_growth}%).")

    return {
        "package_name": current.get("package_name"),
        "checks": checks,
        "errors": sum(c["status"] == "error" for c in checks),
        "warnings": sum(c["status"] == "warning" for c in checks),
    }
