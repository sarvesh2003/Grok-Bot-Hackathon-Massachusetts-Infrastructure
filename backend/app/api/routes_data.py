"""Data, evidence, and governance endpoints owned by Person 1."""

from fastapi import APIRouter, HTTPException

from app.contracts import (
    BuildingProfile,
    DataQualityFlag,
    EvidenceRecord,
    ExistingCommitment,
    OverrideProposal,
    PublicConcern,
    ReviewStatus,
)
from app.data import (
    DataUnavailableError,
    get_building_profile,
    get_evidence_records,
    list_building_profiles,
    list_commitments,
    list_public_concerns,
)
from app.evidence.conflicts import sync_conflicts
from app.evidence.quality import data_quality_flags
from app.governance.api import router as governance_router
from app.governance.overrides import list_proposals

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


@router.get("/conflicts", response_model=list[OverrideProposal])
def conflicts(building_id: str | None = None) -> list[OverrideProposal]:
    try:
        sync_conflicts(building_id)
        return [
            proposal
            for proposal in list_proposals(building_id)
            if proposal.status in (ReviewStatus.PROPOSED, ReviewStatus.ESCALATED)
        ]
    except DataUnavailableError as exc:
        raise _unavailable(exc) from exc


@router.get("/data_quality", response_model=list[DataQualityFlag])
def data_quality(building_id: str | None = None) -> list[DataQualityFlag]:
    try:
        return data_quality_flags(building_id)
    except DataUnavailableError as exc:
        raise _unavailable(exc) from exc


@router.get("/commitments", response_model=list[ExistingCommitment])
def commitments(building_id: str | None = None) -> list[ExistingCommitment]:
    try:
        return [ExistingCommitment(**row) for row in list_commitments(building_id)]
    except DataUnavailableError as exc:
        raise _unavailable(exc) from exc


@router.get("/evidence", response_model=list[EvidenceRecord])
def evidence(building_id: str, system: str | None = None) -> list[EvidenceRecord]:
    try:
        records = get_evidence_records(building_id, system)
        try:
            from app.extraction.evidence import consultant_evidence
        except ImportError:
            consultant_records = []
        else:
            consultant_records = consultant_evidence(building_id, system)
        seen = {record.id for record in records}
        for record in consultant_records:
            if record.id not in seen:
                records.append(record)
                seen.add(record.id)
        return records
    except DataUnavailableError as exc:
        raise _unavailable(exc) from exc
