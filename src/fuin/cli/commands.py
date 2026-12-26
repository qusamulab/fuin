"""One handler per command, called with the parsed arguments and the parser."""

import argparse
import json
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager

from fuin.aab import bundle_info
from fuin.apk import get_apk_info
from fuin.axml.constants import UNKNOWN_PACKAGE
from fuin.cli.output import print_analysis, print_sizes
from fuin.packer import PackOptions, pack_apk
from fuin.release import device, release_check, signers
from fuin.reporting import analyze_targets, format_report, generate_report
from fuin.reporting.inventory import inventory, size_report

_INPUT_ERRORS = (OSError, RuntimeError, ValueError, zipfile.BadZipFile)


@contextmanager
def _input_errors_as_usage(parser: argparse.ArgumentParser) -> Iterator[None]:
    """Report an unusable input file or option as a usage error, without a traceback."""
    try:
        yield
    except _INPUT_ERRORS as exc:
        parser.error(str(exc))


def _is_bundle(path: str) -> bool:
    return path.lower().endswith(".aab")


def _read_artifact(path: str) -> dict:
    if _is_bundle(path):
        return bundle_info(path)
    data = get_apk_info(path)
    if data.get("error") or data["package_name"] == UNKNOWN_PACKAGE or not data["dex_count"]:
        raise ValueError(f"Cannot read a valid APK from {path}")
    return data


def _read_with_baseline(path: str, baseline_path: str | None) -> tuple[dict, dict | None]:
    current = _read_artifact(path)
    if not baseline_path:
        return current, None
    baseline = _read_artifact(baseline_path)
    if baseline["package_name"] != current["package_name"] or _is_bundle(path) != _is_bundle(
        baseline_path
    ):
        raise ValueError("Baseline must belong to the same package and artifact type")
    return current, baseline


def pack(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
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


def analyze(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:

    if _is_bundle(args.input):
        _analyze_bundle(args, parser)
        return
    result = analyze_targets(
        args.input,
        encrypt_native=not args.no_native_encrypt,
        encrypt_assets=not args.no_resource_encrypt,
        exclude_files=args.exclude_files,
    )
    if args.json:
        print(json.dumps(result, indent=2))
        return
    print_analysis(result)


def _analyze_bundle(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:

    with _input_errors_as_usage(parser):
        info = _read_artifact(args.input)
        report = size_report(inventory(args.input, info))
        if args.json:
            print(json.dumps({**report, "bundle": info}, indent=2))
        else:
            print_sizes(info, report)


def size(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:

    if args.limit < 1:
        parser.error("Require a positive size report limit.")
    with _input_errors_as_usage(parser):
        info, base = _read_with_baseline(args.input, args.baseline)
        report = size_report(
            inventory(args.input, info),
            inventory(args.baseline, base) if base else None,
            args.limit,
        )
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print_sizes(info, report)


def sbom(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:

    with _input_errors_as_usage(parser):
        data = inventory(args.input, _read_artifact(args.input))
        print(json.dumps(data["sbom"], indent=2))


def check(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:

    with _input_errors_as_usage(parser):
        current, baseline = _read_with_baseline(args.input, args.baseline)
        cert = signers.normalize_cert(args.cert_sha256) if args.cert_sha256 is not None else None
        if args.max_growth < 0 or (args.min_target_sdk is not None and args.min_target_sdk < 1):
            parser.error("Require a non-negative growth limit and positive SDK level")
        result = release_check(
            current,
            signers.check_signature(args.input, cert)
            if cert
            else signers.check_signature(args.input),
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


def smoke_test(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:

    try:
        report = device.smoke_test(args.input, args.serial, args.seconds, replace=args.replace)
    except device.LaunchFailure as exc:
        # A failed launch is still a result: print it so it can be recorded.
        report = {"sha256": exc.digest, "status": "fail", "observed_seconds": args.seconds}
        print(json.dumps(report))
        parser.exit(1, f"Smoke test failed: {exc}\n")
    except _INPUT_ERRORS as exc:
        parser.exit(1, f"Smoke test failed: {exc}\n")
    print(json.dumps(report))
