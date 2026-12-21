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


def normalize_cert(value: str) -> str:
    digest = value.strip().lower().replace(":", "")
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Expected a SHA-256 certificate fingerprint (64 hex digits).")
    return digest


def _apk_signers(path: str) -> list[tuple[str, str]]:
    tool = find_build_tool("apksigner")
    if not tool:
        raise FileNotFoundError
    result = run_tool(
        [tool, "verify", "--print-certs", str(Path(path).resolve())],
        check=False,
        timeout=45,
    )
    if result.returncode:
        raise ValueError
    names = re.findall(r"^Signer #(\d+) certificate DN:[ \t]*(.+)$", result.stdout, re.MULTILINE)
    digests = dict(
        re.findall(
            r"^Signer #(\d+) certificate SHA-256 digest:[ \t]*([a-fA-F0-9:]+)\s*$",
            result.stdout,
            re.MULTILINE,
        )
    )
    return [(dn, normalize_cert(digests[i]) if i in digests else "") for i, dn in names]


def verify_signers(path: str, expected: str | None = None) -> tuple[tuple[str, str], str | None]:
    """Return the check and a verified single-signer fingerprint for future comparisons."""
    bundle = path.lower().endswith(".aab")
    try:
        if bundle:
            from fuin.reporting.bundle import bundle_signers

            signers = bundle_signers(path)
        else:
            signers = _apk_signers(path)
    except FileNotFoundError:
        tool = "JDK 17+" if bundle else "Android build-tools (apksigner)"
        return ("error", f"Signature unverified. Install {tool}."), None
    except OSError, RuntimeError, ValueError:
        tool = "JDK 17+ and jarsigner" if bundle else "Java and apksigner"
        return ("error", f"Signature verification failed. Check the artifact and {tool}."), None
    if not signers:
        return ("error", "Could not read the signing certificate."), None
    if any(
        re.search(r"(?:^|,)\s*CN\s*=\s*(Android|Fuin) Debug\s*(?:,|$)", dn, re.I)
        for dn, _ in signers
    ):
        return ("error", "Signed with a debug certificate."), None
    digest = signers[0][1] if len(signers) == 1 else None
    if expected is not None:
        if not digest or digest != normalize_cert(expected):
            return (
                "error",
                "Expected a single matching signing certificate. SHA-256 mismatch or unavailable.",
            ), None
        return ("pass", f"Signing certificate matches SHA-256 {digest}."), digest
    message = (
        f"Signature verified. Certificate SHA-256 {digest}."
        if digest
        else "Signature verified. No standard debug certificate detected."
    )
    return ("pass", message), digest or None


def check_signature(path: str, expected: str | None = None) -> tuple[str, str]:
    return verify_signers(path, expected)[0]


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
    if require_version and not current.get("version_code"):
        add("Version code", "error", "Missing positive version code.")
    elif old.get("version_code") is not None:
        before, after = old["version_code"], current.get("version_code")
        if after is None or after <= before:
            add(
                "Version code",
                "error" if require_version else "warning",
                f"Expected a version code greater than {before}.",
            )
        else:
            add("Version code", "pass", f"Increased from {before} to {after}.")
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

    size_label = "AAB size" if "modules" in current else "APK size"
    growth = diff["size_delta_percent"]
    if growth is None:
        add(size_label, "skipped", "No previous size available.")
    else:
        over = 100 * diff["size_delta_bytes"] > max_growth * old["file_size_bytes"]
        add(size_label, "warning" if over else "pass", f"{growth:+g}% (limit +{max_growth}%).")

    return {
        "package_name": current.get("package_name"),
        "checks": checks,
        "errors": sum(c["status"] == "error" for c in checks),
        "warnings": sum(c["status"] == "warning" for c in checks),
    }
