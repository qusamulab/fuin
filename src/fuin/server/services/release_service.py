"""Inspect signed outputs and move a package's release pointer atomically."""

from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from fuin.apk import sha256_file
from fuin.reporting.release import release_check, verify_signers
from fuin.server.config import get_server_settings
from fuin.server.database import App, BuildRelease
from fuin.server.pipeline import analyze_apk
from fuin.server.repositories import AppRepository
from fuin.server.schemas import AppInfo, Promotion
from fuin.server.services.app_service import app_info


def _artifact(entry: App) -> str:
    if not entry.packed_apk_path or not Path(entry.packed_apk_path).is_file():
        raise HTTPException(404, "Packed APK unavailable.")
    if entry.package_name in ("", "unknown"):
        raise HTTPException(422, "Cannot release an unidentified package.")
    return entry.packed_apk_path


def inspect_output(entry: App, previous: App | None) -> tuple[dict, dict]:
    path = _artifact(entry)
    if sha256_file(path) != entry.apk_signature:
        raise HTTPException(409, "Stored APK does not match the recorded file SHA-256.")
    current = analyze_apk(path)
    if current["package_name"] != entry.package_name or not current["has_classes_dex"]:
        raise HTTPException(422, "Invalid output or unexpected package name.")
    base = previous.release if previous and previous.app_id != entry.app_id else None
    expected = get_server_settings().expected_cert_sha256 or (base.certificate if base else None)
    signature, cert = verify_signers(path, expected)
    if signature[0] == "pass" and not cert:
        signature = ("error", "Production requires one verifiable signing certificate.")
    report = release_check(current, signature, base.output if base else None, require_version=True)
    test = entry.launch
    status, message = "skipped", "No device test recorded for this APK."
    if test:
        status = "pass" if test.passed else "error"
        message = (
            f"Process stayed alive for {test.observed_seconds}s."
            if test.passed
            else "Launch failed. Test the APK again before release."
        )
        if test.launch_ms is not None:
            message += f" Startup {test.launch_ms} ms."
        report["test_recorded_at"] = test.recorded_at.isoformat() + "Z"
        report["errors"] += int(not test.passed)
    report["checks"].append({"name": "Device test", "status": status, "message": message})
    report.update(
        certificate=cert,
        expected_certificate=expected,
        base_id=base.app_id if base else None,
        baseline="Production" if base else None,
        artifact="Packed APK",
    )
    return report, current


def promote(entry: App, apps: AppRepository, body: Promotion) -> tuple[AppInfo, bool]:
    _artifact(entry)
    if entry.release and entry.release.channel == body.channel:
        return app_info(entry), False
    if entry.release and entry.release.channel == "production":
        raise HTTPException(
            409, "Promote a replacement before moving the current Production build."
        )
    prior = apps.active(entry.package_name, body.channel)
    production = body.channel == "production"
    if production:
        if body.base_id != (prior.app_id if prior else None):
            raise HTTPException(409, "Production changed. Review the signed output again.")
        report, output = inspect_output(entry, prior)
        if report["errors"]:
            raise HTTPException(422, "Resolve the release errors before promoting to Production.")
    try:
        if prior and prior.release:
            prior.release.channel = None
            apps.session.flush()
        if not entry.release:
            entry.release = BuildRelease(package_name=entry.package_name)
        release = entry.release
        release.channel = body.channel
        if production:
            release.published_at = datetime.now(UTC).replace(tzinfo=None)
            release.certificate = report["certificate"]
            release.output = output
        apps.session.flush()
        result = app_info(entry)
        apps.session.commit()
        return result, production
    except (IntegrityError, StaleDataError) as exc:
        raise HTTPException(409, "Another release changed. Refresh and review again.") from exc
