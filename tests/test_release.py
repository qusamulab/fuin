import json
import sys
from subprocess import CompletedProcess

import pytest

from fuin import cli
from fuin.axml.info import parse_manifest
from fuin.reporting import release
from tests.fixtures import make_axml, make_minimal_apk


@pytest.mark.parametrize("debuggable", [True, False, None])
def test_debuggable_attribute_and_android_default(debuggable):
    info = parse_manifest(make_axml(debuggable=debuggable))
    assert info["debuggable"] is bool(debuggable)
    assert parse_manifest(b"invalid")["debuggable"] is None


def test_build_diff_preserves_unknowns_and_reports_only_real_permission_changes():
    diff = release.compare_builds(
        {"permissions": ["B", "A"], "file_size_bytes": 100},
        {"permissions": ["B", "C", "C"], "file_size_bytes": 90, "dex_count": 1},
    )
    assert diff["permissions"] == {"added": ["C"], "removed": ["A"]}
    assert diff["fields"]["dex_count"] == {"before": None, "after": 1}
    assert diff["size_delta_bytes"] == diff["size_delta_percent"] == -10
    assert release.compare_builds({}, {"permissions": ["A"]})["permissions"] is None
    assert release.compare_builds({"file_size_bytes": 0}, {})["size_delta_percent"] is None


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Android Debug", "error"),
        ("Fuin Debug", "error"),
        ("Example Release", "pass"),
    ],
)
def test_signature_detection(monkeypatch, name, expected):
    monkeypatch.setattr(release, "find_build_tool", lambda _: "apksigner")

    def verify(argv, **kwargs):
        assert argv[1:3] == ["verify", "--print-certs"]
        return CompletedProcess(argv, 0, f"Signer #1 certificate DN: O=Example, CN={name}, C=US\n")

    monkeypatch.setattr(release, "run_tool", verify)
    assert release.check_signature("app.apk")[0] == expected


def test_release_review_thresholds_and_sdk():
    current = {
        "debuggable": True,
        "target_sdk": 33,
        "min_sdk": 24,
        "permissions": ["CAMERA"],
        "file_size_bytes": 110,
    }
    previous = {"permissions": [], "file_size_bytes": 100}
    data = release.release_check(current, ("pass", "Verified"), previous, min_target_sdk=35)
    assert data["errors"] == 2
    assert data["warnings"] == 1
    assert any("CAMERA" in c["message"] for c in data["checks"])
    current["file_size_bytes"] = 111
    assert release.release_check(current, ("pass", "Verified"), previous)["warnings"] == 2


def test_check_command_strict_mode_uses_baseline(tmp_path, monkeypatch, capsys):
    before = tmp_path / "before.apk"
    after = tmp_path / "after.apk"
    manifest = make_axml(min_sdk=23, target_sdk=35)
    before.write_bytes(make_minimal_apk(manifest=manifest))
    after.write_bytes(make_minimal_apk(manifest=manifest, extra_files={"assets/test": b"1"}))
    monkeypatch.setattr(release, "check_signature", lambda _: ("pass", "Verified"))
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
    cli.main()
    assert json.loads(capsys.readouterr().out)["warnings"] == 1
    monkeypatch.setattr(sys, "argv", [*args, "--strict"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
