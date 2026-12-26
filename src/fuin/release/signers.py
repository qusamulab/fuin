"""Verify who signed an APK or app bundle."""

import re
from pathlib import Path

from fuin.aab.signers import bundle_signers
from fuin.apk.tools import find_build_tool, run_tool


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
        signers = bundle_signers(path) if bundle else _apk_signers(path)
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
