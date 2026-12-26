from fuin.release import release_check


def test_release_review_thresholds_and_sdk():
    current = {
        "debuggable": True,
        "target_sdk": 33,
        "min_sdk": 24,
        "permissions": ["CAMERA"],
        "file_size_bytes": 110,
    }
    previous = {"permissions": [], "file_size_bytes": 100}
    data = release_check(current, ("pass", "Verified"), previous, min_target_sdk=35)
    assert data["errors"] == 2
    assert data["warnings"] == 1
    assert any("CAMERA" in c["message"] for c in data["checks"])
    current["file_size_bytes"] = 111
    assert release_check(current, ("pass", "Verified"), previous)["warnings"] == 2
