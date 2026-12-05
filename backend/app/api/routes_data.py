"""Data, evidence, and governance endpoints owned by Person 1."""

from fastapi import APIRouter, HTTPException

from app.contracts import BuildingProfile, EvidenceRecord, PublicConcern
from app.data import (
    DataUnavailableError,
    get_building_profile,
    get_evidence_records,
    list_building_profiles,
    list_public_concerns,
)
from app.governance.api import router as governance_router

router = APIRouter(prefix="/api", tags=["data"])
router.include_router(governance_router)


def _unavailable(exc: DataUnavailableError) -> HTTPException:
    return HTTPException(status_code=503, detail=str(exc))


@router.get("/buildings", response_model=list[BuildingProfile])
def buildings() -> list[BuildingProfile]:
    try:
        return list_building_profiles()
    except DataUnavailableError as exc:
        raise _unavailable(exc) from exc


@router.get("/buildings/{building_id}", response_model=BuildingProfile)
def building(building_id: str) -> BuildingProfile:
    try:
        profile = get_building_profile(building_id)
    except DataUnavailableError as exc:
        raise _unavailable(exc) from exc
    if profile is None:
        raise HTTPException(status_code=404, detail=f"Unknown building_id {building_id}")
    return profile


@router.get("/concerns", response_model=list[PublicConcern])
def concerns() -> list[PublicConcern]:
    try:
        return list_public_concerns()
    except DataUnavailableError as exc:
        raise _unavailable(exc) from exc


@router.get("/evidence", response_model=list[EvidenceRecord])
def evidence(building_id: str, system: str | None = None) -> list[EvidenceRecord]:
    try:
        return get_evidence_records(building_id, system)
    except DataUnavailableError as exc:
        raise _unavailable(exc) from exc
