"""Search, edit and compare build history and summarize storage."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from fuin.reporting.inventory import size_report
from fuin.reporting.release import compare_builds
from fuin.server.config import get_server_settings
from fuin.server.deps import Apps, CurrentApp, verify_api_key
from fuin.server.repositories import AppChangedError
from fuin.server.schemas import AppInfo, BuildDetails, Stage, StatusResponse
from fuin.server.services import app_service
from fuin.server.services.storage_service import storage_usage

log = logging.getLogger(__name__)

router = APIRouter(prefix="/apps", dependencies=[Depends(verify_api_key)])


@router.get(
    "",
    responses={
        200: {
            "headers": {
                "X-Total-Count": {
                    "description": "Number of matching apps before pagination",
                    "schema": {"type": "integer"},
                }
            }
        }
    },
)
def list_apps(
    apps: Apps,
    response: Response,
    q: Annotated[
        str,
        Query(max_length=256, description="Package name, app ID, SHA-256, tag or note substring"),
    ] = "",
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    offset: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0,
    favorites: bool = False,
    stage: Stage | None = None,
) -> list[AppInfo]:
    """List newest first. Omit limit and offset to return all matching builds."""
    entries, total = apps.list_newest_first(
        search=q, limit=limit, offset=offset, favorites=favorites, stage=stage
    )
    response.headers["X-Total-Count"] = str(total)
    return [app_service.app_info(a) for a in entries]


@router.get("/storage")
def storage(apps: Apps) -> dict:
    return {
        **storage_usage(apps),
        "cleanup_days": get_server_settings().cleanup_older_than_days,
    }


@router.patch("/{app_id}")
def edit_build(entry: CurrentApp, apps: Apps, details: BuildDetails) -> AppInfo:
    try:
        return app_service.edit_build(entry, apps, details)
    except AppChangedError as exc:
        raise HTTPException(409, "Build changed. Refresh and retry.") from exc


@router.get("/{app_id}/compare")
def compare(entry: CurrentApp, apps: Apps, base_id: str) -> dict:
    base = apps.get(base_id)
    if base is None:
        raise HTTPException(404, "Baseline build not found.")
    if (
        base_id == entry.app_id
        or base.package_name != entry.package_name
        or entry.package_name in ("", "unknown")
    ):
        raise HTTPException(422, "Choose two different builds of the same package.")
    sizes = (
        size_report(entry.inventory.data, base.inventory.data)
        if entry.inventory and base.inventory
        else None
    )
    return {
        "sizes": sizes,
        "base_id": base_id,
        "app_id": entry.app_id,
        "package_name": entry.package_name,
        **compare_builds(base.analysis or {}, entry.analysis or {}),
    }


@router.delete("/{app_id}", response_model=StatusResponse)
def delete_app(entry: CurrentApp, apps: Apps):
    if entry.release and entry.release.channel == "production":
        raise HTTPException(
            409, "Promote a replacement before deleting the current Production build."
        )
    app_id = entry.app_id
    try:
        app_service.delete_apps(apps, [entry])
    except AppChangedError as exc:
        raise HTTPException(status_code=409, detail="App changed. Refresh and retry.") from exc
    log.info("deleted app_id=%s", app_id)
    return StatusResponse(status="deleted")
