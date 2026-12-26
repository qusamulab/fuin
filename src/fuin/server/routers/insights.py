"""Package history, input size and SBOM for a stored build."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from fuin.axml.constants import UNKNOWN_PACKAGE
from fuin.reporting.inventory import size_report
from fuin.server.database import App
from fuin.server.deps import Apps, CurrentApp, verify_api_key

router = APIRouter(dependencies=[Depends(verify_api_key)])


def _history_point(app: App) -> dict:
    info = app.analysis or {}
    permissions = info.get("permissions")
    return {
        "app_id": app.app_id,
        "created_at": app.created_at,
        "version_name": info.get("version_name"),
        "version_code": info.get("version_code"),
        "file_size_bytes": info.get("file_size_bytes"),
        "permissions": len(set(permissions)) if permissions is not None else None,
        "target_sdk": info.get("target_sdk"),
        "min_sdk": info.get("min_sdk"),
    }


@router.get("/apps/{app_id}/history")
def history(
    entry: CurrentApp, apps: Apps, limit: Annotated[int, Query(ge=1, le=200)] = 30
) -> list[dict]:
    if entry.package_name == UNKNOWN_PACKAGE:
        raise HTTPException(422, "Cannot group unidentified packages.")
    return [_history_point(app) for app in apps.history(entry.package_name, limit)]


def _input_inventory(entry: App) -> dict:
    if not entry.inventory:
        raise HTTPException(404, "Input inventory unavailable for this older build.")
    return entry.inventory.data


@router.get("/apps/{app_id}/size")
def sizes(entry: CurrentApp, apps: Apps) -> dict:
    current = _input_inventory(entry)
    base = apps.active(entry.package_name)
    prior = base.inventory if base and base.app_id != entry.app_id else None
    return {
        **size_report(current, prior.data if prior else None),
        "base_id": prior.app_id if prior else None,
    }


@router.get("/apps/{app_id}/sbom")
def sbom(entry: CurrentApp) -> dict:
    return _input_inventory(entry)["sbom"]
