"""Orchestrates a single packing job: runs the pipeline in a worker thread,
persists results to the database, and dispatches webhooks.
"""

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from fuin.reporting.inventory import inventory
from fuin.server.config import get_server_settings
from fuin.server.database import App, BuildInventory
from fuin.server.database.repositories import AppRepository, JobRepository
from fuin.server.files import temporary_apk
from fuin.server.jobs import Job, JobStatus
from fuin.server.pipeline import PackOptions, analyze_apk, run_pipeline
from fuin.server.schemas import PackedApp
from fuin.server.services import webhook_service

log = logging.getLogger(__name__)


def update_job_record(
    engine,
    job_id: str,
    *,
    status: str | None = None,
    step: str | None = None,
    pct: int | None = None,
    app_id: str | None = None,
    error: str | None = None,
) -> None:
    """Update a JobRecord row. Swallows DB errors so they cannot kill the pack job."""
    fields: dict[str, Any] = {}
    if status:
        fields["status"] = status
    if step:
        fields["progress_step"] = step
    if pct is not None:
        fields["progress_pct"] = pct
    if app_id:
        fields["app_id"] = app_id
    if error:
        fields["error"] = error
    if status in ("done", "error"):
        fields["finished_at"] = datetime.now(UTC)

    try:
        with Session(engine) as session:
            JobRepository(session).update(job_id, **fields)
            session.commit()
    except Exception as e:
        log.warning("failed to update job record %s: %s", job_id, e)


def _save_app(
    engine,
    *,
    analysis: dict,
    snapshot: dict,
    apk_sig: str,
    packed_path: str,
    webhook_urls: list[str],
) -> App:
    with Session(engine) as session:
        entry = App(
            package_name=analysis.get("package_name", "unknown"),
            apk_signature=apk_sig,
            packed_apk_path=packed_path,
            analysis=analysis,
            inventory=BuildInventory(data=snapshot),
        )
        AppRepository(session).add(entry, webhook_urls)
        session.commit()
        session.refresh(entry)
        return entry


async def run_pack_job(
    engine,
    job: Job,
    apk_bytes: bytes,
    *,
    webhook_url: str,
    options: PackOptions,
) -> None:
    """Run the pack pipeline asynchronously and persist results."""
    try:
        with temporary_apk(apk_bytes) as tmp_path:
            job.push({"status": JobStatus.running})
            update_job_record(engine, job.job_id, status="running")

            loop = asyncio.get_running_loop()
            analysis = await asyncio.to_thread(analyze_apk, tmp_path)

            if not analysis.get("has_classes_dex"):
                raise ValueError("APK does not contain classes.dex")

            def _on_progress(step: str, pct: int) -> None:
                # Apply state changes and notify every subscriber on the event loop.
                job.push_threadsafe(loop, {"status": "running", "step": step, "pct": pct})
                update_job_record(engine, job.job_id, status="running", step=step, pct=pct)

            snapshot = await asyncio.to_thread(inventory, tmp_path, analysis)
            packed = await asyncio.to_thread(
                run_pipeline, tmp_path, progress=_on_progress, options=options
            )

            webhook_urls = await asyncio.to_thread(
                webhook_service.parse_urls, webhook_url, get_server_settings().webhook_url
            )
            entry = await asyncio.to_thread(
                _save_app,
                engine,
                analysis=analysis,
                snapshot=snapshot,
                apk_sig=packed.sha256,
                packed_path=packed.path,
                # Slack and Discord URLs contain credentials. Never persist them.
                webhook_urls=[
                    url for url in webhook_urls if not webhook_service.chat_provider(url)
                ],
            )

            result: dict[str, Any] = PackedApp(
                app_id=entry.app_id,
                package_name=entry.package_name,
                apk_signature=packed.sha256,
                analysis=analysis,
                report=packed.report,
            ).model_dump()

            job.push({"status": JobStatus.done, "step": "done", "pct": 100, "result": result})
            update_job_record(
                engine, job.job_id, status="done", step="done", pct=100, app_id=entry.app_id
            )
            log.info("packed app_id=%s package=%s", entry.app_id, entry.package_name)

            webhook_service.fire(webhook_urls, {"event": "pack.done", "result": result})

    except Exception as exc:
        log.exception("pack job %s failed", job.job_id)
        message = _client_safe_error(exc)
        job.push({"status": JobStatus.error, "step": "error", "pct": 0, "error": message})
        update_job_record(engine, job.job_id, status="error", step="error", pct=0, error=message)


def _client_safe_error(exc: Exception) -> str:
    """What the client is told a failure was.

    ``str(exc)`` on an OSError carries the server's temp and keystore paths,
    and that string is served verbatim by ``GET /jobs/{id}``. The full
    exception is already in the log with its traceback.
    """
    if isinstance(exc, ValueError):
        # Raised deliberately by the packer for bad input — safe and useful.
        return str(exc)
    return f"{type(exc).__name__} while packing; see the server log for details"
