"""Packed-app listing, downloads, ProGuard mapping and deletion."""

import logging
import re
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse

from fuin.server.config import get_server_settings
from fuin.server.deps import Apps, CurrentApp, verify_api_key
from fuin.server.repositories import AppChangedError
from fuin.server.schemas import AppInfo, MappingUploaded, StatusResponse
from fuin.server.services.app_service import delete_apps, save_mapping
from fuin.server.uploads import validate_mapping_upload

log = logging.getLogger(__name__)

router = APIRouter(prefix="/apps", dependencies=[Depends(verify_api_key)])


def _safe_package_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._\-]", "_", name) or "unknown"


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
        str, Query(max_length=256, description="Package name, app ID or SHA-256 substring")
    ] = "",
    limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    offset: Annotated[int, Query(ge=0, le=2**31 - 1)] = 0,
) -> list[AppInfo]:
    """List newest first. Omit limit and offset to return all matching builds."""
    entries, total = apps.list_newest_first(search=q, limit=limit, offset=offset)
    response.headers["X-Total-Count"] = str(total)
    return [
        AppInfo(
            app_id=a.app_id,
            package_name=a.package_name,
            apk_signature=a.apk_signature,
            analysis=a.analysis,
            has_mapping=bool(a.mapping_path and Path(a.mapping_path).is_file()),
            created_at=a.created_at.isoformat() if a.created_at else None,
        )
        for a in entries
    ]


@router.get("/{app_id}/download")
def download_packed_apk(entry: CurrentApp):
    if not entry.packed_apk_path or not Path(entry.packed_apk_path).is_file():
        raise HTTPException(status_code=404, detail="Packed APK not found on disk")
    return FileResponse(
        entry.packed_apk_path,
        media_type="application/vnd.android.package-archive",
        filename=f"{_safe_package_name(entry.package_name)}_packed.apk",
    )


@router.post("/{app_id}/mapping/upload", response_model=MappingUploaded)
def upload_mapping(entry: CurrentApp, apps: Apps, file: UploadFile = File(...)):
    settings = get_server_settings()
    size = validate_mapping_upload(file, settings.max_mapping_bytes)
    app_id = entry.app_id
    try:
        save_mapping(apps, entry, file.file, Path(settings.packed_apk_dir) / "mappings")
    except AppChangedError as exc:
        raise HTTPException(status_code=409, detail="App changed. Refresh and retry.") from exc
    return MappingUploaded(status="uploaded", app_id=app_id, size_bytes=size)


@router.get("/{app_id}/mapping")
def download_mapping(entry: CurrentApp):
    if not entry.mapping_path or not Path(entry.mapping_path).is_file():
        raise HTTPException(status_code=404, detail="No mapping file for this app")
    return FileResponse(
        entry.mapping_path,
        media_type="text/plain",
        filename=f"{_safe_package_name(entry.package_name)}_mapping.txt",
    )


@router.delete("/{app_id}", response_model=StatusResponse)
def delete_app(entry: CurrentApp, apps: Apps):
    app_id = entry.app_id
    try:
        delete_apps(apps, [entry])
    except AppChangedError as exc:
        raise HTTPException(status_code=409, detail="App changed. Refresh and retry.") from exc
    log.info("deleted app_id=%s", app_id)
    return StatusResponse(status="deleted")
