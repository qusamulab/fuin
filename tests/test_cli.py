import json
import sys
import zipfile
from subprocess import CompletedProcess

import pytest

from fuin.aab import info
from fuin.cli import main
from fuin.release import signers
from tests.fixtures import make_axml, make_minimal_apk


@pytest.mark.parametrize(
    "flags",
    [
        [],
        ["--exclude", "lib/arm64-v8a/libkeep.so", "--exclude", "assets/keep.json"],
        ["--no-native-encrypt"],
        ["--no-resource-encrypt"],
        ["--no-native-encrypt", "--no-resource-encrypt"],
    ],
)
def test_cli_preview_matches_actual_packed_targets(tmp_path, monkeypatch, capsys, flags):
    original = tmp_path / "input.apk"
    packed = tmp_path / "output.apk"
    optional_files = {
        "lib/arm64-v8a/libkeep.so": b"keep library",
        "lib/arm64-v8a/libencrypt.so": b"encrypt library",
        "assets/keep.json": b"keep asset",
        "assets/keep.json.backup": b"encrypt backup",
    }
    original_bytes = make_minimal_apk(
        extra_dex={"classes2.dex": b"extra dex"}, extra_files=optional_files
    )
    original.write_bytes(original_bytes)
    monkeypatch.setenv("FUIN_VERIFY_SIGNATURE", "false")

    monkeypatch.setattr(sys, "argv", ["fuin-pack", "analyze", str(original), "--json", *flags])
    main()
    preview = json.loads(capsys.readouterr().out)

    monkeypatch.setattr(
        sys,
        "argv",
        ["fuin-pack", "pack", str(original), str(packed), "--report-json", *flags],
    )
    main()
    report = json.loads(capsys.readouterr().out)

    with zipfile.ZipFile(packed) as archive:
        names = archive.namelist()
        native_manifest = (
            json.loads(archive.read("assets/native_lib_manifest.json"))
            if "assets/native_lib_manifest.json" in names
            else []
        )
        asset_map = (
            json.loads(archive.read("assets/res_map.json"))
            if "assets/res_map.json" in names
            else {}
        )
        native_targets = {entry["original_path"] for entry in native_manifest}
        asset_targets = set(asset_map)
        assert native_targets == {entry["name"] for entry in preview["native_libs"]["files"]}
        assert asset_targets == {entry["name"] for entry in preview["assets"]["files"]}
        assert set(report["encrypted_targets"]["dex_files"]) == {
            entry["name"] for entry in preview["dex"]["files"]
        }
        for name, content in optional_files.items():
            if name in native_targets | asset_targets:
                assert name not in names
            else:
                assert archive.read(name) == content

    assert original.read_bytes() == original_bytes


def test_cli_human_analysis_explains_coverage_basis(minimal_apk, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["fuin-pack", "analyze", minimal_apk])

    main()

    output = capsys.readouterr().out
    assert "Uncompressed content:" in output
    assert "% of uncompressed content" in output


def test_check_command_strict_mode_uses_baseline(tmp_path, monkeypatch, capsys):
    before = tmp_path / "before.apk"
    after = tmp_path / "after.apk"
    manifest = make_axml(min_sdk=23, target_sdk=35)
    before.write_bytes(make_minimal_apk(manifest=manifest))
    after.write_bytes(make_minimal_apk(manifest=manifest, extra_files={"assets/test": b"1"}))
    monkeypatch.setattr(signers, "check_signature", lambda _: ("pass", "Verified"))
    args = [
        "fuin-pack",
        "check",
        str(after),
        "--baseline",
        str(before),
        "--max-growth",
        "0",
        "--json",
    ]
    monkeypatch.setattr(sys, "argv", args)
    main()
    assert json.loads(capsys.readouterr().out)["warnings"] == 1
    monkeypatch.setattr(sys, "argv", [*args, "--strict"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1


def test_analyze_and_check_aab(tmp_path, monkeypatch, capsys):
    path = tmp_path / "sample.aab"
    with zipfile.ZipFile(path, "w") as z:
        for name in (
            "BundleConfig.pb",
            "base/manifest/AndroidManifest.xml",
            "feature/manifest/AndroidManifest.xml",
            "base/dex/classes.dex",
            "feature/assets/sample",
        ):
            z.writestr(name, b"test")
    xml = """<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="org.demo" android:versionCode="7">
        <uses-sdk android:minSdkVersion="23" android:targetSdkVersion="35" />
        <uses-permission android:name="android.permission.CAMERA" />
        <application><activity /></application></manifest>"""
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        return CompletedProcess(cmd, 0, xml)

    monkeypatch.delenv("FUIN_BUNDLETOOL_JAR", raising=False)
    monkeypatch.setattr(info.shutil, "which", lambda name: name)
    monkeypatch.setattr(info, "run_tool", run)
    monkeypatch.setattr(signers, "bundle_signers", lambda _: [("CN=Release", "aa" * 32)])
    monkeypatch.setattr(sys, "argv", ["fuin-pack", "analyze", str(path), "--json"])
    main()
    data = json.loads(capsys.readouterr().out)
    assert calls[0][1] == "validate"
    assert data["bundle"]["modules"] == ["base", "feature"]
    assert data["bundle"]["permissions"] == ["android.permission.CAMERA"]
    assert data["bundle"]["version_code"] == 7
    assert data["categories"]["Assets"] == 4
    monkeypatch.setattr(
        sys, "argv", ["fuin-pack", "check", str(path), "--json", "--cert-sha256", "bb" * 32]
    )
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 1
    assert json.loads(capsys.readouterr().out)["errors"] == 1
