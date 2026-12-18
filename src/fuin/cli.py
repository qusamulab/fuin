"""fuin packer — CLI entry point.

fuin-pack pack <input.apk> <output.apk> [options]
fuin-pack analyze <input.apk>
fuin-pack check <input.apk> [--baseline <previous.apk>] [--strict]
"""

import argparse
import json
import logging

from fuin.packer import PackOptions, pack_apk
from fuin.reporting import fmt_size, format_report, generate_report
from fuin.reporting.analyze import TargetAnalysis

log = logging.getLogger(__name__)


def _pack(args: argparse.Namespace) -> None:
    options = PackOptions(
        app_class=args.app_class or None,
        encrypt_native=not args.no_native_encrypt,
        encrypt_assets=not args.no_resource_encrypt,
        exclude_files=tuple(args.exclude_files),
        encrypt_strings=args.encrypt_strings,
        root_detection=args.root_detection,
        emulator_detection=args.emulator_detection,
        strict_manifest_patch=args.strict_manifest_patch,
        verify_signature=args.verify_signature,
        keystore_path=args.keystore,
        keystore_alias=args.key_alias,
        keystore_store_pass=args.store_pass,
        keystore_key_pass=args.key_pass,
    )
    pack_apk(args.input, args.output, options=options)

    if args.report or args.report_json:
        report = generate_report(args.input, args.output)
        if args.report_json:
            print(json.dumps(report, indent=2))
        else:
            print(format_report(report))


def _analyze(args: argparse.Namespace) -> None:
    from fuin.reporting import analyze_targets

    result = analyze_targets(
        args.input,
        encrypt_native=not args.no_native_encrypt,
        encrypt_assets=not args.no_resource_encrypt,
        exclude_files=args.exclude_files,
    )
    if args.json:
        print(json.dumps(result, indent=2))
        return
    _print_analysis(result)


def _check(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    from fuin.apk import get_apk_info
    from fuin.reporting import release

    def read(path: str) -> dict:
        data = get_apk_info(path)
        if data.get("error") or data["package_name"] == "unknown" or not data["dex_count"]:
            parser.error(f"Cannot read a valid APK from {path}")
        return data

    current = read(args.input)
    baseline = read(args.baseline) if args.baseline else None
    if baseline and baseline["package_name"] != current["package_name"]:
        parser.error("Baseline must belong to the same package")
    if args.max_growth < 0 or (args.min_target_sdk is not None and args.min_target_sdk < 1):
        parser.error("Require a non-negative growth limit and positive SDK level")
    result = release.release_check(
        current,
        release.check_signature(args.input),
        baseline,
        min_target_sdk=args.min_target_sdk,
        max_growth=args.max_growth,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for item in result["checks"]:
            print(f"[{item['status']}] {item['name']} — {item['message']}")
    if result["errors"] or (args.strict and result["warnings"]):
        raise SystemExit(1)


def _print_analysis(result: TargetAnalysis) -> None:
    print("=== Fuin Encryption Analysis ===")
    print()

    sections = (
        ("DEX files", result["dex"]),
        ("Native libraries", result["native_libs"]),
        ("User assets", result["assets"]),
    )
    for label, section in sections:
        files = section["files"]
        if not files and label != "DEX files":
            print(f"{label}: none selected")
            print()
            continue
        print(f"{label} ({len(files)} total, {fmt_size(section['total_size'])}):")
        for f in files:
            print(f"  ✓ {f['name']}  ({fmt_size(f['size'])})")
        print()

    summary = result["summary"]
    print("--- Summary ---")
    print(f"  Total encryptable files: {summary['total_files']}")
    print(f"  Total encryptable size:  {fmt_size(summary['total_size'])}")
    print(f"  APK total size:          {fmt_size(summary['apk_size'])}")
    print(f"  Uncompressed content:    {fmt_size(summary['content_size'])}")
    print(f"  Protection coverage:     {summary['coverage_percent']:.1f}% of uncompressed content")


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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fuin", description="Android DEX Packer")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    pack_p = sub.add_parser("pack", help="Pack and encrypt an APK")
    pack_p.add_argument("input", help="Input APK path")
    pack_p.add_argument("output", help="Output (protected) APK path")
    pack_p.add_argument("--app-class", help="Original Application class name (optional)")
    pack_p.add_argument("--keystore", help="Keystore path (overrides FUIN_KEYSTORE_PATH)")
    pack_p.add_argument("--key-alias", help="Key alias (overrides FUIN_KEYSTORE_ALIAS)")
    pack_p.add_argument(
        "--store-pass", help="Keystore password (overrides FUIN_KEYSTORE_STORE_PASS)"
    )
    pack_p.add_argument("--key-pass", help="Key password (overrides FUIN_KEYSTORE_KEY_PASS)")
    pack_p.add_argument("--report", action="store_true", help="Print pack diff report")
    pack_p.add_argument("--report-json", action="store_true", help="Print pack diff report as JSON")
    # The flags below default to ``None`` rather than ``False`` so that leaving
    # one off defers to the corresponding FUIN_* environment variable, while
    # passing it still wins. See PackOptions.
    pack_p.add_argument(
        "--root-detection", action="store_true", default=None, help="Enable root detection"
    )
    pack_p.add_argument(
        "--emulator-detection", action="store_true", default=None, help="Enable emulator detection"
    )
    _add_target_options(pack_p)
    pack_p.add_argument(
        "--encrypt-strings",
        action="store_true",
        default=None,
        help="Enable DEX string obfuscation",
    )
    pack_p.add_argument(
        "--no-strict-manifest-patch",
        dest="strict_manifest_patch",
        action="store_false",
        default=None,
        help="Allow best-effort packing when StubApplication cannot be inserted",
    )
    pack_p.add_argument(
        "--verify-signature",
        action="store_true",
        default=None,
        help="Run apksigner verify after signing",
    )

    analyze_p = sub.add_parser("analyze", help="Preview what will be encrypted in an APK")
    analyze_p.add_argument("input", help="Input APK path")
    analyze_p.add_argument("--json", action="store_true", help="Output as JSON")
    _add_target_options(analyze_p)

    check = sub.add_parser("check", help="Check a release APK before distribution")
    check.add_argument("input", help="APK to verify")
    check.add_argument("--baseline", help="Previous APK of the same package")
    check.add_argument("--min-target-sdk", type=int, help="Lowest acceptable target API")
    check.add_argument(
        "--max-growth", type=int, default=10, help="Size growth warning threshold (%%)"
    )
    check.add_argument("--strict", action="store_true", help="Fail on warnings too")
    check.add_argument("--json", action="store_true", help="Output as JSON")

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if args.command == "pack":
        _pack(args)
    elif args.command == "analyze":
        _analyze(args)
    elif args.command == "check":
        _check(args, parser)


if __name__ == "__main__":
    main()
