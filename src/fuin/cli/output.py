"""Human-readable output for the inspection commands."""

import json

from fuin.reporting import fmt_size
from fuin.reporting.analyze import TargetAnalysis


def print_analysis(result: TargetAnalysis) -> None:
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


def print_sizes(info: dict, report: dict) -> None:
    print(info["package_name"], info.get("version_name") or "", fmt_size(report["size_bytes"]))
    if "modules" in info:
        print("Modules:", ", ".join(info["modules"]))
        print("Base manifest:", json.dumps(info, ensure_ascii=False))
    for category, size in report["categories"].items():
        print(f"{category:20} {fmt_size(size)}")
    print("Largest files:")
    for row in report["largest"]:
        print(fmt_size(row["bytes"]), row["name"])
    if report["changes"] is not None:
        print("Largest changes:")
        for row in report["changes"]:
            print(f"{row['delta_bytes']:+} B", row["name"])
