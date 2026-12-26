from subprocess import CompletedProcess

import pytest

from fuin.release import device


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
