"""Inspect signed outputs and move a package's release pointer atomically."""

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from fuin.apk import sha256_file
from fuin.release import release_check, verify_signers
from fuin.server.config import get_server_settings
from fuin.server.database import App, BuildRelease, LaunchResult
from fuin.server.database.repositories import AppRepository
from fuin.server.database.timestamps import to_iso_utc, utc_now
from fuin.server.errors import conflict_on
from fuin.server.files import existing_file
from fuin.server.pipeline import analyze_apk
from fuin.server.schemas import AppInfo, Promotion
from fuin.server.services.app_service import app_info


def _artifact(entry: App) -> str:
    path = existing_file(entry.packed_apk_path)
    if path is None:
        raise HTTPException(404, "Packed APK unavailable.")
    if not entry.is_identified:
        raise HTTPException(422, "Cannot release an unidentified package.")
    return path


def _launch_check(test: LaunchResult | None) -> dict:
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
    return {"name": "Device test", "status": status, "message": message}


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
    launch = _launch_check(entry.launch)
    report["checks"].append(launch)
    report["errors"] += int(launch["status"] == "error")
    if entry.launch:
        report["test_recorded_at"] = to_iso_utc(entry.launch.recorded_at)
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
    if entry.is_production:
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
    with conflict_on(
        IntegrityError,
        StaleDataError,
        detail="Another release changed. Refresh and review again.",
    ):
        if prior and prior.release:
            # Free the channel first: it is unique per package.
            prior.release.channel = None
            apps.session.flush()
        if not entry.release:
            entry.release = BuildRelease(package_name=entry.package_name)
        release = entry.release
        release.channel = body.channel
        if production:
            release.published_at = utc_now()
            release.certificate = report["certificate"]
            release.output = output
        apps.session.flush()
        result = app_info(entry)
        apps.session.commit()
    return result, production
