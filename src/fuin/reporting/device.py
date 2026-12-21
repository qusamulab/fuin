"""Local, explicit ADB smoke test for a launcher APK on a test device."""

import os
import re
import shutil
import time
from pathlib import Path

from fuin.apk import get_apk_info, sha256_file
from fuin.apk.tools import run_tool


class LaunchFailure(RuntimeError):
    """The device installed the APK but the launch check failed."""

    def __init__(self, digest: str, reason: str):
        super().__init__(reason)
        self.digest = digest


def smoke_test(path: str, serial: str | None, seconds: int, *, replace: bool = False) -> dict:
    if not 1 <= seconds <= 120:
        raise ValueError("Observation time must be between 1 and 120 seconds.")
    package = get_apk_info(path)["package_name"]
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", package):
        raise ValueError("Invalid APK package name.")
    adb = shutil.which("adb")
    sdk = os.getenv("ANDROID_HOME") or os.getenv("ANDROID_SDK_ROOT")
    if not adb and sdk:
        candidate = Path(sdk) / "platform-tools" / "adb"
        if candidate.is_file():
            adb = str(candidate)
    if not adb:
        raise FileNotFoundError("Install Android platform-tools and put adb on PATH.")
    devices = [
        row.split()[0]
        for row in run_tool([adb, "devices"], timeout=15).stdout.splitlines()
        if row.split()[1:] == ["device"]
    ]
    if serial is None and len(devices) == 1:
        serial = devices[0]
    if not serial or serial not in devices:
        raise ValueError("Choose one connected, authorized device with --serial (see adb devices).")

    def invoke(*args: str, timeout: float = 20, check: bool = True) -> str:
        result = run_tool([adb, "-s", serial, *args], check=check, timeout=timeout)
        return result.stdout.strip()

    # Modern adb replaces by default. Explicitly avoid updating an installed app.
    if not replace and invoke("shell", "pm", "path", package, check=False).startswith("package:"):
        raise ValueError("Already installed. Use --replace to update the test device.")
    digest = sha256_file(path)
    install = invoke(
        "install", *(["-r"] if replace else []), str(Path(path).resolve()), timeout=180
    )
    if "Success" not in install:
        raise RuntimeError("APK installation failed.")
    if digest != sha256_file(path):
        raise ValueError("APK changed during installation. Test the saved download again.")
    resolved = invoke(
        "shell",
        "cmd",
        "package",
        "resolve-activity",
        "--brief",
        "-a",
        "android.intent.action.MAIN",
        "-c",
        "android.intent.category.LAUNCHER",
        package,
    )
    component = resolved.split("\n")[-1]
    if not re.fullmatch(re.escape(package) + r"/[.a-zA-Z0-9_]+", component):
        raise LaunchFailure(digest, "No enabled MAIN/LAUNCHER activity for this package.")
    try:
        start = invoke(
            "shell",
            "am",
            "start",
            "-W",
            "-S",
            "-a",
            "android.intent.action.MAIN",
            "-c",
            "android.intent.category.LAUNCHER",
            "-n",
            component,
            timeout=30,
            check=False,
        )
    except RuntimeError as exc:
        raise LaunchFailure(digest, "Timed out waiting for the launcher.") from exc
    if not re.search(r"(?m)^Status:\s*ok\s*$", start):
        raise LaunchFailure(
            digest, "Launcher did not start. Check for an enabled MAIN/LAUNCHER activity."
        )
    # A changed PID also catches a process that crashed and was restarted.
    pid = invoke("shell", "pidof", package, check=False)
    if not pid.isdecimal():
        raise LaunchFailure(digest, "App exited at launch or has no default package process.")
    for _ in range(seconds):
        time.sleep(1)
        if invoke("shell", "pidof", package, check=False) != pid:
            raise LaunchFailure(
                digest, "App stopped or restarted during the launch check. Inspect device logs."
            )
    # Android can leave a crashed process around while a dialog awaits input.
    crash = invoke("logcat", "-b", "crash", "-d", "-t", "64", f"--pid={pid}", check=False)
    if f"Process: {package}, PID: {pid}" in crash or "Fatal signal " in crash:
        raise LaunchFailure(digest, "Android reported a crash during launch.")
    duration = re.search(r"TotalTime:\s*(\d+)", start)
    return {
        "sha256": digest,
        "status": "pass",
        "observed_seconds": seconds,
        "launch_ms": int(duration[1]) if duration else None,
    }
