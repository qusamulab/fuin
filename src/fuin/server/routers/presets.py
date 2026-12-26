"""Saved packing options per package."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.exc import IntegrityError

from fuin.server.database import BuildPreset
from fuin.server.deps import DbSession, verify_api_key
from fuin.server.errors import conflict_on
from fuin.server.schemas import Preset

router = APIRouter(dependencies=[Depends(verify_api_key)])

Package = Annotated[
    str, Path(pattern=r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$", max_length=255)
]


@router.get("/presets/{package}")
def get_preset(package: Package, db: DbSession) -> Preset | None:
    row = db.get(BuildPreset, package)
    return Preset.model_validate(row.options) if row else None


@router.put("/presets/{package}")
def save_preset(package: Package, db: DbSession, body: Preset) -> Preset:
    db.merge(BuildPreset(package_name=package, options=body.model_dump()))
    with conflict_on(IntegrityError, detail="Preset changed. Try again."):
        db.commit()
    return body


@router.delete("/presets/{package}")
def delete_preset(package: Package, db: DbSession) -> dict:
    db.query(BuildPreset).filter_by(package_name=package).delete()
    db.commit()
    return {"status": "deleted"}
