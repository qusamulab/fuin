"""Deciding whether a build is fit to release: signer, policy and device checks."""

from fuin.release.checks import release_check
from fuin.release.comparison import compare_builds
from fuin.release.device import LaunchFailure, smoke_test
from fuin.release.signers import check_signature, normalize_cert, verify_signers

__all__ = [
    "LaunchFailure",
    "check_signature",
    "compare_builds",
    "normalize_cert",
    "release_check",
    "smoke_test",
    "verify_signers",
]
