"""Analyze and pack endpoints."""

import asyncio

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from fuin.aab import bundle_info
from fuin.config import get_settings
from fuin.release import check_signature, release_check
from fuin.reporting.inventory import inventory, size_report
from fuin.server import pipeline
from fuin.server.background import spawn
from fuin.server.database.repositories import AppRepository
from fuin.server.deps import Apps, Jobs, get_engine, verify_api_key
from fuin.server.files import temporary_apk
from fuin.server.jobs import create_job
from fuin.server.schemas import JobAccepted
from fuin.server.services.pack_service import run_pack_job
from fuin.server.uploads import read_apk_upload

router = APIRouter(dependencies=[Depends(verify_api_key)])


def _parse_exclusions(value: str) -> tuple[str, ...]:
    return tuple(name.strip() for name in value.split(",") if name.strip())


@router.post("/analyze")
async def analyze_apk_targets(
    apps: Apps,
    file: UploadFile = File(...),
    exclude_files: str = Form(default=""),
    encrypt_native: bool = Form(default=True),
    encrypt_assets: bool = Form(default=True),
    check_release: bool = Form(default=False),
):
    if (file.filename or "").lower().endswith(".aab"):
        return await _analyze_bundle(file, check_release=check_release)

    apk_bytes = await read_apk_upload(file)
    options = pipeline.PackOptions(
        encrypt_native=encrypt_native,
        encrypt_assets=encrypt_assets,
        exclude_files=_parse_exclusions(exclude_files),
    )
    with temporary_apk(apk_bytes) as path:
        targets = await asyncio.to_thread(pipeline.analyze_targets, path, options)
        if not check_release:
            return targets
        return {**targets, **await _review_release(path, apps)}


async def _analyze_bundle(file: UploadFile, *, check_release: bool) -> dict:
    data = await read_apk_upload(file, bundle=True)
    with temporary_apk(data, bundle=True) as path:
        try:
            info = await asyncio.to_thread(bundle_info, path)
            contents = await asyncio.to_thread(inventory, path, info)
        except FileNotFoundError as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        result = {"bundle": info, "sizes": size_report(contents), "sbom": contents["sbom"]}
        if check_release:
            signature = await asyncio.to_thread(check_signature, path)
            result["release"] = {
                **release_check(info, signature),
                "artifact": "AAB · base manifest",
            }
        return result


async def _review_release(path: str, apps: AppRepository) -> dict:
    """Check an uploaded APK against Production, or the latest build without one."""
    current = await asyncio.to_thread(pipeline.analyze_apk, path)
    signature = await asyncio.to_thread(check_signature, path)
    production = await asyncio.to_thread(apps.active, current["package_name"])
    previous = production or await asyncio.to_thread(apps.latest, current["package_name"])
    contents = await asyncio.to_thread(inventory, path, current)

    def compare_sizes() -> dict:
        prior = previous.inventory if previous else None
        return size_report(contents, prior.data if prior else None)

    sizes = await asyncio.to_thread(compare_sizes)
    report = release_check(
        current,
        signature,
        previous.analysis if previous else None,
        temporary_signing=not get_settings().has_signing_keystore,
    )
    report["base_id"] = previous.app_id if previous else None
    report["baseline"] = "Production" if production else "Latest"
    return {"release": report, "sizes": sizes, "sbom": contents["sbom"]}


@router.post("/pack", response_model=JobAccepted)
async def pack_apk(
    jobs: Jobs,
    file: UploadFile = File(...),
    app_class: str = Form(default=""),
    webhook_url: str = Form(default=""),
    exclude_files: str = Form(default=""),
    encrypt_native: bool = Form(default=True),
    encrypt_assets: bool = Form(default=True),
    # Omitting these defers to the corresponding FUIN_* setting; see PackOptions.
    encrypt_strings: bool | None = Form(default=None),
    root_detection: bool | None = Form(default=None),
    emulator_detection: bool | None = Form(default=None),
):
    apk_bytes = await read_apk_upload(file)
    options = pipeline.PackOptions(
        app_class=app_class or None,
        encrypt_native=encrypt_native,
        encrypt_assets=encrypt_assets,
        encrypt_strings=encrypt_strings,
        root_detection=root_detection,
        emulator_detection=emulator_detection,
        exclude_files=_parse_exclusions(exclude_files),
    )

    job = create_job()
    jobs.create(job.job_id)
    jobs.session.commit()

    spawn(
        run_pack_job(
            get_engine(),
            job,
            apk_bytes,
            webhook_url=webhook_url,
            options=options,
        )
    )
    return JobAccepted(job_id=job.job_id)
