"""Authenticated release operations and lightweight build reports."""

import asyncio
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.exc import IntegrityError

from fuin.reporting.inventory import size_report
from fuin.server.config import get_server_settings
from fuin.server.database import BuildPreset, LaunchResult
from fuin.server.deps import Apps, CurrentApp, DbSession, verify_api_key
from fuin.server.schemas import AppInfo, LaunchReport, Preset, Promotion
from fuin.server.services import release_service, webhook_service

router = APIRouter(dependencies=[Depends(verify_api_key)])
Package = Annotated[
    str, Path(pattern=r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$", max_length=255)
]


@router.get("/apps/{app_id}/checks")
def checks(entry: CurrentApp, apps: Apps) -> dict:
    return release_service.inspect_output(entry, apps.active(entry.package_name))[0]


@router.put("/apps/{app_id}/smoke-test")
def record_test(entry: CurrentApp, db: DbSession, body: LaunchReport) -> LaunchReport:
    if body.sha256 != entry.apk_signature:
        raise HTTPException(
            409, "Test report belongs to a different APK. Download and test this build."
        )
    db.merge(
        LaunchResult(
            app_id=entry.app_id,
            passed=body.status == "pass",
            observed_seconds=body.observed_seconds,
            launch_ms=body.launch_ms,
            recorded_at=datetime.now(UTC).replace(tzinfo=None),
        )
    )
    try:
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "Test report changed. Try again.") from exc
    return body


@router.put("/apps/{app_id}/release")
async def promote(entry: CurrentApp, apps: Apps, body: Promotion) -> AppInfo:
    result, notify = await asyncio.to_thread(release_service.promote, entry, apps, body)
    if notify:
        urls = await asyncio.to_thread(
            webhook_service.parse_urls, get_server_settings().webhook_url
        )
        webhook_service.fire(
            urls,
            {
                "event": "release.production",
                "result": {
                    "app_id": result.app_id,
                    "package_name": result.package_name,
                    "apk_signature": result.apk_signature,
                    "published_at": result.published_at,
                },
            },
        )
    return result


@router.get("/apps/{app_id}/history")
def history(
    entry: CurrentApp, apps: Apps, limit: Annotated[int, Query(ge=1, le=200)] = 30
) -> list[dict]:
    if entry.package_name == "unknown":
        raise HTTPException(422, "Cannot group unidentified packages.")
    result = []
    for app in apps.history(entry.package_name, limit):
        info = app.analysis or {}
        perms = info.get("permissions")
        result.append(
            {
                "app_id": app.app_id,
                "created_at": app.created_at,
                "version_name": info.get("version_name"),
                "version_code": info.get("version_code"),
                "file_size_bytes": info.get("file_size_bytes"),
                "permissions": len(set(perms)) if perms is not None else None,
                "target_sdk": info.get("target_sdk"),
                "min_sdk": info.get("min_sdk"),
            }
        )
    return result


@router.get("/apps/{app_id}/size")
def sizes(entry: CurrentApp, apps: Apps) -> dict:
    if not entry.inventory:
        raise HTTPException(404, "Input inventory unavailable for this older build.")
    base = apps.active(entry.package_name)
    prior = base.inventory if base and base.app_id != entry.app_id else None
    return {
        **size_report(entry.inventory.data, prior.data if prior else None),
        "base_id": prior.app_id if prior else None,
    }


@router.get("/apps/{app_id}/sbom")
def sbom(entry: CurrentApp) -> dict:
    if not entry.inventory:
        raise HTTPException(404, "Input inventory unavailable for this older build.")
    return entry.inventory.data["sbom"]


@router.get("/presets/{package}")
def get_preset(package: Package, db: DbSession) -> Preset | None:
    row = db.get(BuildPreset, package)
    return Preset.model_validate(row.options) if row else None


@router.put("/presets/{package}")
def save_preset(package: Package, db: DbSession, body: Preset) -> Preset:
    db.merge(BuildPreset(package_name=package, options=body.model_dump()))
    try:
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "Preset changed. Try again.") from exc
    return body


@router.delete("/presets/{package}")
def delete_preset(package: Package, db: DbSession) -> dict:
    db.query(BuildPreset).filter_by(package_name=package).delete()
    db.commit()
    return {"status": "deleted"}
