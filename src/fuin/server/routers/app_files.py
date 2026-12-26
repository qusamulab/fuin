"""APK downloads and ProGuard mapping operations, including R8 Retrace."""

import re
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse

from fuin.server.config import get_server_settings
from fuin.server.database.repositories import AppChangedError
from fuin.server.deps import Apps, CurrentApp, verify_api_key
from fuin.server.errors import conflict_on
from fuin.server.files import existing_file
from fuin.server.schemas import MappingUploaded, RetraceRequest
from fuin.server.services.app_service import save_mapping
from fuin.server.services.retrace_service import retrace
from fuin.server.uploads import validate_mapping_upload

router = APIRouter(prefix="/apps", dependencies=[Depends(verify_api_key)])


def _safe_package_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._\-]", "_", name) or "unknown"


@router.post("/{app_id}/retrace")
async def retrace_crash(entry: CurrentApp, body: RetraceRequest, response: Response) -> dict:
    mapping = existing_file(entry.mapping_path)
    if mapping is None:
        raise HTTPException(404, "Upload a mapping file for this build first.")
    response.headers["Cache-Control"] = "no-store"
    return {"stack_trace": await retrace(mapping, body.stack_trace)}


@router.get("/{app_id}/download")
def download_packed_apk(entry: CurrentApp):
    path = existing_file(entry.packed_apk_path)
    if path is None:
        raise HTTPException(status_code=404, detail="Packed APK not found on disk")
    return FileResponse(
        path,
        media_type="application/vnd.android.package-archive",
        filename=f"{_safe_package_name(entry.package_name)}_packed.apk",
    )


@router.post("/{app_id}/mapping/upload", response_model=MappingUploaded)
def upload_mapping(entry: CurrentApp, apps: Apps, file: UploadFile = File(...)):
    settings = get_server_settings()
    size = validate_mapping_upload(file, settings.max_mapping_bytes)
    app_id = entry.app_id
    with conflict_on(AppChangedError, detail="App changed. Refresh and retry."):
        save_mapping(apps, entry, file.file, Path(settings.packed_apk_dir) / "mappings")
    return MappingUploaded(status="uploaded", app_id=app_id, size_bytes=size)


@router.get("/{app_id}/mapping")
def download_mapping(entry: CurrentApp):
    path = existing_file(entry.mapping_path)
    if path is None:
        raise HTTPException(status_code=404, detail="No mapping file for this app")
    return FileResponse(
        path,
        media_type="text/plain",
        filename=f"{_safe_package_name(entry.package_name)}_mapping.txt",
    )
