"""The ``fuin-pack`` command line. Each command registers its handler as ``args.run``."""

import argparse

from fuin.cli import commands


def _add_target_options(parser: argparse.ArgumentParser) -> None:
    """Keep pack and analyze selection flags identical."""
    parser.add_argument("--no-native-encrypt", action="store_true", help="Disable .so encryption")
    parser.add_argument(
        "--no-resource-encrypt", action="store_true", help="Disable asset encryption"
    )
    parser.add_argument(
        "--exclude",
        dest="exclude_files",
        action="append",
        default=[],
        metavar="ENTRY",
        help="Leave this exact native library or asset entry unencrypted (repeatable)",
    )


def _add_pack_command(sub: argparse._SubParsersAction) -> None:
    pack = sub.add_parser("pack", help="Pack and encrypt an APK")
    pack.set_defaults(run=commands.pack)
    pack.add_argument("input", help="Input APK path")
    pack.add_argument("output", help="Output (protected) APK path")
    pack.add_argument("--app-class", help="Original Application class name (optional)")
    pack.add_argument("--keystore", help="Keystore path (overrides FUIN_KEYSTORE_PATH)")
    pack.add_argument("--key-alias", help="Key alias (overrides FUIN_KEYSTORE_ALIAS)")
    pack.add_argument("--store-pass", help="Keystore password (overrides FUIN_KEYSTORE_STORE_PASS)")
    pack.add_argument("--key-pass", help="Key password (overrides FUIN_KEYSTORE_KEY_PASS)")
    pack.add_argument("--report", action="store_true", help="Print pack diff report")
    pack.add_argument("--report-json", action="store_true", help="Print pack diff report as JSON")
    # The flags below default to ``None`` rather than ``False`` so that leaving
    # one off defers to the corresponding FUIN_* environment variable, while
    # passing it still wins. See PackOptions.
    pack.add_argument(
        "--root-detection", action="store_true", default=None, help="Enable root detection"
    )
    pack.add_argument(
        "--emulator-detection", action="store_true", default=None, help="Enable emulator detection"
    )
    _add_target_options(pack)
    pack.add_argument(
        "--encrypt-strings",
        action="store_true",
        default=None,
        help="Enable DEX string obfuscation",
    )
    pack.add_argument(
        "--no-strict-manifest-patch",
        dest="strict_manifest_patch",
        action="store_false",
        default=None,
        help="Allow best-effort packing when StubApplication cannot be inserted",
    )
    pack.add_argument(
        "--verify-signature",
        action="store_true",
        default=None,
        help="Run apksigner verify after signing",
    )


def _add_inspection_commands(sub: argparse._SubParsersAction) -> None:
    analyze = sub.add_parser(
        "analyze", help="Preview APK targets or read Android App Bundle metadata"
    )
    analyze.set_defaults(run=commands.analyze)
    analyze.add_argument("input", help="Input APK or AAB path")
    analyze.add_argument("--json", action="store_true", help="Output as JSON")
    _add_target_options(analyze)

    size = sub.add_parser("size", help="Break down compressed APK or AAB size")
    size.set_defaults(run=commands.size)
    size.add_argument("input")
    size.add_argument("--baseline")
    size.add_argument("--limit", type=int, default=10, help="Number of largest files and changes")
    size.add_argument("--json", action="store_true")

    sbom = sub.add_parser("sbom", help="Print a CycloneDX inventory for an APK or AAB")
    sbom.set_defaults(run=commands.sbom)
    sbom.add_argument("input")


def _add_release_commands(sub: argparse._SubParsersAction) -> None:
    smoke = sub.add_parser(
        "smoke-test", help="Install and launch an APK on a local ADB test device"
    )
    smoke.set_defaults(run=commands.smoke_test)
    smoke.add_argument("input")
    smoke.add_argument("--serial", help="Device serial from adb devices")
    smoke.add_argument("--seconds", type=int, default=5, help="Observation window (1-120 seconds)")
    smoke.add_argument("--replace", action="store_true", help="Allow replacing an installed app")

    check = sub.add_parser("check", help="Check a release APK or AAB before distribution")
    check.set_defaults(run=commands.check)
    check.add_argument("input", help="APK or AAB to verify")
    check.add_argument("--baseline", help="Previous APK or AAB of the same package")
    check.add_argument("--min-target-sdk", type=int, help="Lowest acceptable target API")
    check.add_argument(
        "--max-growth", type=int, default=10, help="Size growth warning threshold (%%)"
    )
    check.add_argument("--cert-sha256", help="Require this signer certificate SHA-256")
    check.add_argument("--strict", action="store_true", help="Fail on warnings too")
    check.add_argument("--json", action="store_true", help="Output as JSON")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fuin", description="Android DEX Packer")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
    sub = parser.add_subparsers(dest="command", required=True)
    _add_pack_command(sub)
    _add_inspection_commands(sub)
    _add_release_commands(sub)
    return parser
