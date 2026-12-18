"""Run the official R8 Retrace tool locally, without retaining crash reports."""

import asyncio
import contextlib
import os
import shutil
from pathlib import Path

from fastapi import HTTPException


def _command() -> list[str]:
    if binary := shutil.which("retrace"):
        return [binary]
    if sdk := os.getenv("ANDROID_HOME"):
        binary = shutil.which(str(Path(sdk) / "cmdline-tools/latest/bin/retrace"))
        if binary:
            return [binary]
    if (jar := os.getenv("FUIN_R8_JAR")) and Path(jar).is_file() and (java := shutil.which("java")):
        return [
            java,
            "-Xmx512m",
            "-cp",
            str(Path(jar).resolve()),
            "com.android.tools.r8.retrace.Retrace",
        ]
    raise HTTPException(503, "Install Android SDK Command-line Tools (retrace) or set FUIN_R8_JAR.")


TIMEOUT_SECONDS = 30
MAX_OUTPUT_BYTES = 2 * 1024 * 1024


async def retrace(mapping: str, trace: str) -> str:
    """Keep crash reports off disk and bound expansion from ambiguous mappings."""
    try:
        process = await asyncio.create_subprocess_exec(
            *_command(),
            "--quiet",
            str(Path(mapping).resolve()),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError as exc:
        raise HTTPException(503, "Unable to run Retrace. Check the Java installation.") from exc

    output = bytearray()
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            if process.stdin is None or process.stdout is None:
                raise HTTPException(503, "Unable to open Retrace streams.")
            process.stdin.write(trace.encode("utf-8"))
            process.stdin.close()
            while chunk := await process.stdout.read(65536):
                if len(output) + len(chunk) > MAX_OUTPUT_BYTES:
                    raise HTTPException(413, "Retrace output too large. Try a shorter trace.")
                output.extend(chunk)
            if await process.wait() or not output.strip():
                raise HTTPException(422, "Retrace failed. Check the mapping and stack trace.")
    except TimeoutError as exc:
        raise HTTPException(504, "Retrace timed out.") from exc
    finally:
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.communicate()
    return output.decode("utf-8", errors="replace")
