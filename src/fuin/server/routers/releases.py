"""Signed-output checks, device test reports and channel promotion."""

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError

from fuin.server.config import get_server_settings
from fuin.server.database import LaunchResult
from fuin.server.database.timestamps import utc_now
from fuin.server.deps import Apps, CurrentApp, DbSession, verify_api_key
from fuin.server.errors import conflict_on
from fuin.server.schemas import AppInfo, LaunchReport, Promotion
from fuin.server.services import release_service, webhook_service

router = APIRouter(dependencies=[Depends(verify_api_key)])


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
            recorded_at=utc_now(),
        )
    )
    with conflict_on(IntegrityError, detail="Test report changed. Try again."):
        db.commit()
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
