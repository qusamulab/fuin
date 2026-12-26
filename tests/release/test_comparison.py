from fuin.release import compare_builds


def test_build_diff_preserves_unknowns_and_reports_only_real_permission_changes():
    diff = compare_builds(
        {"permissions": ["B", "A"], "file_size_bytes": 100},
        {"permissions": ["B", "C", "C"], "file_size_bytes": 90, "dex_count": 1},
    )
    assert diff["permissions"] == {"added": ["C"], "removed": ["A"]}
    assert diff["fields"]["dex_count"] == {"before": None, "after": 1}
    assert diff["size_delta_bytes"] == diff["size_delta_percent"] == -10
    assert compare_builds({}, {"permissions": ["A"]})["permissions"] is None
    assert compare_builds({"file_size_bytes": 0}, {})["size_delta_percent"] is None
