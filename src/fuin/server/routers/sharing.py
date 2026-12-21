"""A revocable capability for one APK. Never put bearer tokens in request URLs."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

import segno
from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from sqlalchemy.exc import IntegrityError

from fuin.server.config import get_server_settings
from fuin.server.database import DownloadLink
from fuin.server.deps import Apps, CurrentApp, DbSession, verify_api_key
from fuin.server.routers.app_files import download_packed_apk
from fuin.server.routers.ui import STATIC_DIR
from fuin.server.schemas import ShareRequest

router = APIRouter()
_private = [Depends(verify_api_key)]


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


@router.post("/apps/{app_id}/share", dependencies=_private)
def share(
    entry: CurrentApp, db: DbSession, request: Request, response: Response, body: ShareRequest
) -> dict:
    if not entry.packed_apk_path or not Path(entry.packed_apk_path).is_file():
        raise HTTPException(404, "Packed APK unavailable.")
    origin = get_server_settings().public_url or str(request.base_url).rstrip("/")
    token = secrets.token_urlsafe(32)
    url = f"{origin}/share#{token}"
    qr = segno.make_qr(url, error="m").png_data_uri(scale=6)
    expiry = _now() + timedelta(minutes=body.minutes)
    db.merge(DownloadLink(app_id=entry.app_id, digest=_digest(token), expires_at=expiry))
    try:
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "Share changed. Retry creating a link.") from exc
    response.headers["Cache-Control"] = "no-store"
    return {"url": url, "qr": qr, "expires_at": expiry.isoformat() + "Z"}


@router.delete("/apps/{app_id}/share", dependencies=_private)
def revoke(entry: CurrentApp, db: DbSession) -> dict:
    db.query(DownloadLink).filter_by(app_id=entry.app_id).delete()
    db.commit()
    return {"status": "revoked"}


@router.get("/share", include_in_schema=False)
def landing() -> HTMLResponse:
    return HTMLResponse(
        (STATIC_DIR / "share.html").read_text(),
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
        },
    )


@router.post("/share/download")
def download(apps: Apps, token: str = Form(default="")):
    link = (
        apps.session.query(DownloadLink)
        .filter(DownloadLink.digest == _digest(token), DownloadLink.expires_at > _now())
        .first()
    )
    app = apps.get(link.app_id) if link else None
    if not app:
        raise HTTPException(404, "Download link expired or revoked.")
    response = download_packed_apk(app)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
