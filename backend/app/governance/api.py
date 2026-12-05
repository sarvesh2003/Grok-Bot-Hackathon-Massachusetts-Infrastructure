"""Governance endpoints (docs/API.md, Person 1 section). `router` has NO prefix: Person 1
includes it into routes_data.py's /api router. /overrides/{id}/review and /decisions are
for the UI only, after an explicit staff click; never expose them to the agent or MCP."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from app.contracts import AuditEvent, DecisionRecord, OverrideProposal, PlanningSnapshot, ReviewStatus
from app.governance import audit, decisions, export, overrides, snapshots

router = APIRouter(tags=["governance"])


class ReviewBody(BaseModel):
    status: ReviewStatus
    reviewer: str
    review_reason: str


class SnapshotBody(BaseModel):
    parent_id: Optional[str] = None
    note: Optional[str] = None
    created_by: Optional[str] = None


class DecisionBody(BaseModel):
    portfolio_id: str
    snapshot_id: str
    approved_by: str
    reason: str


def _not_found(e: KeyError) -> HTTPException:
    return HTTPException(status_code=404, detail=f"not found: {e.args[0]}")


@router.post("/overrides/{override_id}/review", response_model=OverrideProposal)
def review(override_id: str, body: ReviewBody) -> OverrideProposal:
    try:
        return overrides.review_override(override_id, body.status, body.reviewer, body.review_reason)
    except KeyError as e:
        raise _not_found(e)
    except overrides.ReviewConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/snapshots", response_model=list[PlanningSnapshot])
def get_snapshots() -> list[PlanningSnapshot]:
    return snapshots.list_snapshots()


@router.post("/snapshots", response_model=PlanningSnapshot)
def post_snapshot(body: SnapshotBody) -> PlanningSnapshot:
    try:
        return snapshots.create_snapshot(body.parent_id, body.note, actor=body.created_by or "ui")
    except KeyError as e:
        raise _not_found(e)


@router.post("/decisions", response_model=DecisionRecord)
def post_decision(body: DecisionBody) -> DecisionRecord:
    try:
        return decisions.create_decision(body.portfolio_id, body.snapshot_id, body.approved_by, body.reason)
    except KeyError as e:
        raise _not_found(e)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/audit", response_model=list[AuditEvent])
def get_audit(target_id: Optional[str] = None) -> list[AuditEvent]:
    return audit.list_audit(target_id)


@router.get("/export/{portfolio_id}.csv", response_class=PlainTextResponse)
def get_export(portfolio_id: str) -> PlainTextResponse:
    try:
        text = export.export_csv(portfolio_id)
    except KeyError as e:
        raise _not_found(e)
    return PlainTextResponse(
        text, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{portfolio_id}.csv"'}
    )
