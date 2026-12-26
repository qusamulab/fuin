"""Local, explicit ADB smoke test for a launcher APK on a test device."""

import os
import re
import shutil
import time
from pathlib import Path

from fuin.apk import get_apk_info, sha256_file
from fuin.apk.tools import run_tool

_PACKAGE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+")
_LAUNCHER_INTENT = (
    "-a",
    "android.intent.action.MAIN",
    "-c",
    "android.intent.category.LAUNCHER",
)


class LaunchFailure(RuntimeError):
    """The device installed the APK but the launch check failed."""

    def __init__(self, digest: str, reason: str):
        super().__init__(reason)
        self.digest = digest


def _find_adb() -> str:
    if adb := shutil.which("adb"):
        return adb
    if sdk := os.getenv("ANDROID_HOME") or os.getenv("ANDROID_SDK_ROOT"):
        candidate = Path(sdk) / "platform-tools" / "adb"
        if candidate.is_file():
            return str(candidate)
    raise FileNotFoundError("Install Android platform-tools and put adb on PATH.")


def _select_device(adb: str, serial: str | None) -> str:
    """The requested device, or the only one connected. Never guesses between several."""
    devices = [
        row.split()[0]
        for row in run_tool([adb, "devices"], timeout=15).stdout.splitlines()
        if row.split()[1:] == ["device"]
    ]
    if serial is None and len(devices) == 1:
        serial = devices[0]
    if not serial or serial not in devices:
        raise ValueError("Choose one connected, authorized device with --serial (see adb devices).")
    return serial


class _TestDevice:
    """One package under test on one device."""

    def __init__(self, adb: str, serial: str, package: str) -> None:
        self._adb = adb
        self._serial = serial
        self.package = package

    def adb(self, *args: str, timeout: float = 20, check: bool = True) -> str:
        argv = [self._adb, "-s", self._serial, *args]
        return run_tool(argv, check=check, timeout=timeout).stdout.strip()

    def install(self, path: str, *, replace: bool) -> str:
        """Install the APK and return the digest of the bytes that were installed."""
        # Modern adb replaces by default. Explicitly avoid updating an installed app.
        if not replace and self.adb("shell", "pm", "path", self.package, check=False).startswith(
            "package:"
        ):
            raise ValueError("Already installed. Use --replace to update the test device.")
        digest = sha256_file(path)
        flags = ["-r"] if replace else []
        output = self.adb("install", *flags, str(Path(path).resolve()), timeout=180)
        if "Success" not in output:
            raise RuntimeError("APK installation failed.")
        if digest != sha256_file(path):
            raise ValueError("APK changed during installation. Test the saved download again.")
        return digest

    def launch(self, digest: str) -> int | None:
        """Start the launcher activity. Returns the startup time when Android reports one."""
        resolved = self.adb(
            "shell",
            "cmd",
            "package",
            "resolve-activity",
            "--brief",
            *_LAUNCHER_INTENT,
            self.package,
        )
        component = resolved.split("\n")[-1]
        if not re.fullmatch(re.escape(self.package) + r"/[.a-zA-Z0-9_]+", component):
            raise LaunchFailure(digest, "No enabled MAIN/LAUNCHER activity for this package.")
        try:
            output = self.adb(
                "shell",
                "am",
                "start",
                "-W",
                "-S",
                *_LAUNCHER_INTENT,
                "-n",
                component,
                timeout=30,
                check=False,
            )
        except RuntimeError as exc:
            raise LaunchFailure(digest, "Timed out waiting for the launcher.") from exc
        if not re.search(r"(?m)^Status:\s*ok\s*$", output):
            raise LaunchFailure(
                digest, "Launcher did not start. Check for an enabled MAIN/LAUNCHER activity."
            )
        duration = re.search(r"TotalTime:\s*(\d+)", output)
        return int(duration[1]) if duration else None

    def observe(self, digest: str, seconds: int) -> None:
        """Require the launched process to survive ``seconds`` without crashing."""
        # A changed PID also catches a process that crashed and was restarted.
        pid = self._pid()
        if not pid.isdecimal():
            raise LaunchFailure(digest, "App exited at launch or has no default package process.")
        for _ in range(seconds):
            time.sleep(1)
            if self._pid() != pid:
                raise LaunchFailure(
                    digest, "App stopped or restarted during the launch check. Inspect device logs."
                )
        # Android can leave a crashed process around while a dialog awaits input.
        crash = self.adb("logcat", "-b", "crash", "-d", "-t", "64", f"--pid={pid}", check=False)
        if f"Process: {self.package}, PID: {pid}" in crash or "Fatal signal " in crash:
            raise LaunchFailure(digest, "Android reported a crash during launch.")

    def _pid(self) -> str:
        return self.adb("shell", "pidof", self.package, check=False)


def smoke_test(path: str, serial: str | None, seconds: int, *, replace: bool = False) -> dict:
    if not 1 <= seconds <= 120:
        raise ValueError("Observation time must be between 1 and 120 seconds.")
    package = get_apk_info(path)["package_name"]
    if not _PACKAGE_NAME.fullmatch(package):
        raise ValueError("Invalid APK package name.")
    adb = _find_adb()
    device = _TestDevice(adb, _select_device(adb, serial), package)

    digest = device.install(path, replace=replace)
    launch_ms = device.launch(digest)
    device.observe(digest, seconds)
    return {
        "sha256": digest,
        "status": "pass",
        "observed_seconds": seconds,
        "launch_ms": launch_ms,
    }
