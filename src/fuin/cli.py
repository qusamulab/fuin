"""fuin packer — CLI entry point.

fuin-pack pack <input.apk> <output.apk> [options]
fuin-pack analyze <input.apk|input.aab>
fuin-pack check <input.apk|input.aab> [--baseline <previous>] [--strict]
fuin-pack size <input.apk|input.aab> [--baseline <previous>]
fuin-pack sbom <input.apk|input.aab>
fuin-pack smoke-test <input.apk> [--serial DEVICE]
"""

import argparse
import json
import logging
import sys
import zipfile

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


def _read_artifact(path: str) -> dict:
    from fuin.apk import get_apk_info
    from fuin.reporting.bundle import bundle_info

    if path.lower().endswith(".aab"):
        return bundle_info(path)
    data = get_apk_info(path)
    if data.get("error") or data["package_name"] == "unknown" or not data["dex_count"]:
        raise ValueError(f"Cannot read a valid APK from {path}")
    return data


def _inputs(args: argparse.Namespace) -> tuple[dict, dict | None]:
    current = _read_artifact(args.input)
    baseline = _read_artifact(args.baseline) if getattr(args, "baseline", None) else None
    if baseline and (
        baseline["package_name"] != current["package_name"]
        or args.input.lower().endswith(".aab") != args.baseline.lower().endswith(".aab")
    ):
        raise ValueError("Baseline must belong to the same package and artifact type")
    return current, baseline


def _inspect(args: argparse.Namespace) -> None:
    from fuin.reporting.inventory import inventory, size_report

    info, base = _inputs(args)
    data = inventory(args.input, info)
    if args.command == "sbom":
        print(json.dumps(data["sbom"], indent=2))
        return
    report = size_report(
        data, inventory(args.baseline, base) if base else None, getattr(args, "limit", 10)
    )
    if args.command == "analyze":
        report["bundle"] = info
    if args.json:
        print(json.dumps(report, indent=2))
        return
    print(info["package_name"], info.get("version_name") or "", fmt_size(report["size_bytes"]))
    if "modules" in info:
        print("Modules:", ", ".join(info["modules"]))
        print("Base manifest:", json.dumps(info, ensure_ascii=False))
    for category, size in report["categories"].items():
        print(f"{category:20} {fmt_size(size)}")
    print("Largest files:")
    for row in report["largest"]:
        print(fmt_size(row["bytes"]), row["name"])
    if base:
        print("Largest changes:")
        for row in report["changes"]:
            print(f"{row['delta_bytes']:+} B", row["name"])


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
    from fuin.reporting import release

    current, baseline = _inputs(args)
    cert = release.normalize_cert(args.cert_sha256) if args.cert_sha256 is not None else None
    if args.max_growth < 0 or (args.min_target_sdk is not None and args.min_target_sdk < 1):
        parser.error("Require a non-negative growth limit and positive SDK level")
    result = release.release_check(
        current,
        release.check_signature(args.input, cert) if cert else release.check_signature(args.input),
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

    analyze_p = sub.add_parser(
        "analyze", help="Preview APK targets or read Android App Bundle metadata"
    )
    analyze_p.add_argument("input", help="Input APK or AAB path")
    analyze_p.add_argument("--json", action="store_true", help="Output as JSON")
    _add_target_options(analyze_p)

    size = sub.add_parser("size", help="Break down compressed APK or AAB size")
    size.add_argument("input")
    size.add_argument("--baseline")
    size.add_argument("--limit", type=int, default=10, help="Number of largest files and changes")
    size.add_argument("--json", action="store_true")
    sbom = sub.add_parser("sbom", help="Print a CycloneDX inventory for an APK or AAB")
    sbom.add_argument("input")
    smoke = sub.add_parser(
        "smoke-test", help="Install and launch an APK on a local ADB test device"
    )
    smoke.add_argument("input")
    smoke.add_argument("--serial", help="Device serial from adb devices")
    smoke.add_argument("--seconds", type=int, default=5, help="Observation window (1-120 seconds)")
    smoke.add_argument("--replace", action="store_true", help="Allow replacing an installed app")

    check = sub.add_parser("check", help="Check a release APK or AAB before distribution")
    check.add_argument("input", help="APK or AAB to verify")
    check.add_argument("--baseline", help="Previous APK or AAB of the same package")
    check.add_argument("--min-target-sdk", type=int, help="Lowest acceptable target API")
    check.add_argument(
        "--max-growth", type=int, default=10, help="Size growth warning threshold (%%)"
    )
    check.add_argument("--cert-sha256", help="Require this signer certificate SHA-256")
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
    try:
        if args.command == "smoke-test":
            from fuin.reporting.device import LaunchFailure, smoke_test

            try:
                report = smoke_test(args.input, args.serial, args.seconds, replace=args.replace)
            except LaunchFailure as exc:
                print(
                    json.dumps(
                        {
                            "sha256": exc.digest,
                            "status": "fail",
                            "observed_seconds": args.seconds,
                        }
                    )
                )
                print(f"Smoke test failed: {exc}", file=sys.stderr)
                raise SystemExit(1) from exc
            print(json.dumps(report))
            return
        if args.command in {"size", "sbom"} or (
            args.command == "analyze" and args.input.lower().endswith(".aab")
        ):
            if args.command == "size" and args.limit < 1:
                parser.error("Require a positive size report limit.")
            _inspect(args)
            return
        if args.command == "check":
            _check(args, parser)
            return
    except (OSError, RuntimeError, ValueError, zipfile.BadZipFile) as exc:
        if args.command == "smoke-test":
            parser.exit(1, f"Smoke test failed: {exc}\n")
        parser.error(str(exc))
    if args.command == "pack":
        _pack(args)
    elif args.command == "analyze":
        _analyze(args)


if __name__ == "__main__":
    main()
