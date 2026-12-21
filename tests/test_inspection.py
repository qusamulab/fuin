import json
import sys
import zipfile
from subprocess import CompletedProcess

import pytest

from fuin import cli
from fuin.reporting import bundle, device, release
from fuin.reporting.inventory import inventory, size_report
from tests.fixtures import make_minimal_apk


def test_sizes_account_for_bytes_and_track_both_added_and_removed_files(tmp_path):
    before = tmp_path / "before.apk"
    after = tmp_path / "after.apk"
    before.write_bytes(make_minimal_apk(extra_files={"assets/old": b"old"}))
    after.write_bytes(make_minimal_apk(extra_files={"lib/arm64-v8a/liba.so": b"new"}))
    old = inventory(str(before), {})
    new = inventory(str(after), {})
    report = size_report(new, old)
    assert sum(report["categories"].values()) == after.stat().st_size
    assert report["categories"]["ZIP & signing"] > 0
    assert {r["name"]: r["delta_bytes"] for r in report["changes"]} == {
        "assets/old": -old["categories"]["Assets"],
        "lib/arm64-v8a/liba.so": new["categories"]["Native libraries"],
    }
    assert size_report(new)["changes"] is None
    assert len(size_report(new, old, 1)["changes"]) == 1


def test_sbom_includes_only_identified_libraries_and_declared_licenses(
    tmp_path, monkeypatch, capsys
):
    path = tmp_path / "release.apk"
    prefix = "META-INF/maven/com.sample/catalog/"
    path.write_bytes(
        make_minimal_apk(
            extra_files={
                prefix + "pom.properties": b"version=1.3\n",
                prefix
                + "pom.xml": b'<project xmlns="urn:demo"><licenses><license><name>MIT</name></license></licenses></project>',
                "META-INF/LICENSE.txt": b"license body",
                "META-INF/androidx.core.version": b"1.5.0\n",
                "assets/demo.jar": b"jar",
                "lib/x86_64/libui.so": b"native",
                "META-INF/oversized.version": b"1" * 70000,
            }
        )
    )
    monkeypatch.setattr(sys, "argv", ["fuin-pack", "sbom", str(path)])
    cli.main()
    bom = json.loads(capsys.readouterr().out)
    assert bom["bomFormat"] == "CycloneDX"
    components = {item["name"]: item for item in bom["components"]}
    assert set(components) == {"catalog", "androidx.core", "demo.jar", "libui.so"}
    assert components["catalog"]["licenses"] == [{"license": {"name": "MIT"}}]
    assert components["catalog"]["version"] == "1.3"
    assert bom["properties"][0]["value"] == "META-INF/LICENSE.txt"
    assert "license body" not in str(bom)


@pytest.mark.parametrize(
    ("signers", "status"),
    [(["aa"], "pass"), (["bb"], "error"), (["aa", "bb"], "error"), ([], "error")],
)
def test_check_signer_pin_requires_one_expected_certificate(monkeypatch, signers, status):
    monkeypatch.setattr(release, "find_build_tool", lambda _: "apksigner")
    lines = "".join(
        f"Signer #{i} certificate DN: CN=Sample\nSigner #{i} certificate SHA-256 digest: {s * 32}\n"
        for i, s in enumerate(signers, 1)
    )
    monkeypatch.setattr(release, "run_tool", lambda cmd, **kw: CompletedProcess(cmd, 0, lines))
    assert release.check_signature("demo.apk", ":".join(["AA"] * 32))[0] == status
    with pytest.raises(ValueError, match="64 hex"):
        release.normalize_cert("123")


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
    monkeypatch.setattr(bundle.shutil, "which", lambda name: name)
    monkeypatch.setattr(bundle, "run_tool", run)
    monkeypatch.setattr(bundle, "bundle_signers", lambda _: [("CN=Release", "aa" * 32)])
    monkeypatch.setattr(sys, "argv", ["fuin-pack", "analyze", str(path), "--json"])
    cli.main()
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
        cli.main()
    assert error.value.code == 1
    assert json.loads(capsys.readouterr().out)["errors"] == 1


@pytest.mark.parametrize(
    "failure", ["multiple", "installed", "launch", "crash", "restart", "dialog", None]
)
def test_device_checks_and_launch_failures(monkeypatch, failure):
    monkeypatch.setattr(device, "get_apk_info", lambda _: {"package_name": "org.demo"})
    monkeypatch.setattr(device, "sha256_file", lambda _: "00" * 32)
    monkeypatch.setattr(device.shutil, "which", lambda _: "adb")
    monkeypatch.setattr(device.time, "sleep", lambda _: None)
    pids = iter(["111", {"crash": "", "restart": "222"}.get(failure, "111")])
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[1] == "devices":
            out = "abc device\n" + ("second device\n" if failure == "multiple" else "")
        elif "path" in cmd:
            out = "package:/data/app.apk" if failure == "installed" else ""
        elif "install" in cmd:
            out = "Success"
        elif "resolve-activity" in cmd:
            out = "org.demo/.Main"
        elif "logcat" in cmd:
            out = "Process: org.demo, PID: 111" if failure == "dialog" else ""
        elif "start" in cmd:
            out = "Error" if failure == "launch" else "Status: ok\nTotalTime: 123\n"
        else:
            out = next(pids)
        return CompletedProcess(cmd, 0, out)

    monkeypatch.setattr(device, "run_tool", run)
    if failure:
        with pytest.raises((RuntimeError, ValueError)):
            device.smoke_test("demo.apk", None, 1)
        if failure in ("multiple", "installed"):
            assert all("install" not in cmd for cmd in calls)
    else:
        assert device.smoke_test("demo.apk", "abc", 1)["launch_ms"] == 123
        assert all(cmd[1:3] == ["-s", "abc"] for cmd in calls[1:])
