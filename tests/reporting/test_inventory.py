import json
import sys

from fuin import cli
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
