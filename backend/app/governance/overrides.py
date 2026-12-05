"""Override proposals and their human review.

register_proposal: for find_conflicts and the agent's propose_override. It only ever
stores status proposed or escalated; it can never accept anything.
review_override: for the UI only (POST /api/overrides/{id}/review after a staff click).
Requires a named person and a reason. Accepted and rejected are final; proposed,
escalated and deferred can be reviewed. Reviews are appended, never edited.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Optional

from app.contracts import OverrideProposal, ReviewStatus
from app.governance import audit
from app.governance.db import connect, now

REGISTRABLE = {ReviewStatus.PROPOSED, ReviewStatus.ESCALATED}
REVIEW_OUTCOMES = {ReviewStatus.ACCEPTED, ReviewStatus.REJECTED, ReviewStatus.DEFERRED}
REVIEWABLE = {ReviewStatus.PROPOSED, ReviewStatus.ESCALATED, ReviewStatus.DEFERRED}
_VERB = {ReviewStatus.ACCEPTED: "accept", ReviewStatus.REJECTED: "reject", ReviewStatus.DEFERRED: "defer"}


class ReviewConflict(ValueError):
    """The override is already in a final state (accepted or rejected)."""


def _body(p: OverrideProposal) -> str:
    return p.model_dump_json(exclude={"status", "reviewer", "review_reason", "reviewed_at"})


def _load(conn: sqlite3.Connection, override_id: str) -> OverrideProposal:
    row = conn.execute("SELECT body, initial_status FROM proposals WHERE id = ?", (override_id,)).fetchone()
    if row is None:
        raise KeyError(override_id)
    p = OverrideProposal(**json.loads(row["body"]), status=ReviewStatus(row["initial_status"]))
    rev = conn.execute(
        "SELECT status, reviewer, reason, at FROM reviews WHERE override_id = ? ORDER BY seq DESC LIMIT 1",
        (override_id,),
    ).fetchone()
    if rev is not None:
        p = p.model_copy(
            update={
                "status": ReviewStatus(rev["status"]),
                "reviewer": rev["reviewer"],
                "review_reason": rev["reason"],
                "reviewed_at": datetime.fromisoformat(rev["at"]),
            }
        )
    return p


def register_proposal(proposal: OverrideProposal, actor: str = "system") -> OverrideProposal:
    """Store a new proposal (status proposed or escalated). Re-registering the same id with
    the same content returns the stored one unchanged; different content is an error."""
    if proposal.status not in REGISTRABLE:
        raise ValueError(f"register_proposal only accepts status proposed or escalated, not {proposal.status.value}")
    if proposal.reviewer or proposal.review_reason or proposal.reviewed_at:
        raise ValueError("a new proposal cannot carry review fields; reviews happen only in the UI")
    body = _body(proposal)
    with connect() as conn:
        row = conn.execute("SELECT body FROM proposals WHERE id = ?", (proposal.id,)).fetchone()
        if row is not None:
            stored = conn.execute("SELECT initial_status FROM proposals WHERE id = ?", (proposal.id,)).fetchone()
            if json.loads(row["body"]) != json.loads(body) or stored["initial_status"] != proposal.status.value:
                raise ValueError(f"override {proposal.id} is already registered with different content")
            return _load(conn, proposal.id)
        conn.execute(
            "INSERT INTO proposals (id, building_id, system, body, initial_status, registered_by, registered_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (proposal.id, proposal.building_id, proposal.system, body, proposal.status.value, actor, now().isoformat()),
        )
        audit.record(conn, actor, f"override.{proposal.status.value}", proposal.id, reason=proposal.reason)
        return _load(conn, proposal.id)


def get_override(override_id: str) -> OverrideProposal:
    with connect() as conn:
        return _load(conn, override_id)


def list_proposals(building_id: Optional[str] = None, status: Optional[ReviewStatus] = None) -> list[OverrideProposal]:
    sql, params = "SELECT id FROM proposals", ()
    if building_id:
        sql, params = sql + " WHERE building_id = ?", (building_id,)
    sql += " ORDER BY registered_at, id"
    with connect() as conn:
        out = [_load(conn, r["id"]) for r in conn.execute(sql, params).fetchall()]
    return [p for p in out if status is None or p.status == status]


def review_override(
    override_id: str, status: ReviewStatus, reviewer: str, review_reason: str
) -> OverrideProposal:
    """A staff member's decision on one override. UI only."""
    status = ReviewStatus(status)
    if status not in REVIEW_OUTCOMES:
        raise ValueError(f"review status must be accepted, rejected or deferred, not {status.value}")
    if not audit.is_human(reviewer):
        raise ValueError("a review needs a named staff reviewer; agents and tools cannot review")
    if not (review_reason and review_reason.strip()):
        raise ValueError("a review needs a reason")
    with connect() as conn:
        current = _load(conn, override_id)
        if current.status not in REVIEWABLE:
            raise ReviewConflict(f"override {override_id} is already {current.status.value}; that is final")
        if status == ReviewStatus.ACCEPTED:
            # One accepted override per building/system: planning cannot apply two corrections
            # to the same row. Staff must reject one (e.g. agent and find_conflicts both proposed it).
            others = conn.execute(
                "SELECT id FROM proposals WHERE building_id = ? AND system = ? AND id != ?",
                (current.building_id, current.system, override_id),
            ).fetchall()
            accepted = [r["id"] for r in others if _load(conn, r["id"]).status == ReviewStatus.ACCEPTED]
            if accepted:
                raise ReviewConflict(
                    f"{current.building_id} / {current.system} already has accepted override {accepted[0]}; "
                    "reject this one or keep the accepted one"
                )
        at = now()
        conn.execute(
            "INSERT INTO reviews (override_id, status, reviewer, reason, at) VALUES (?, ?, ?, ?, ?)",
            (override_id, status.value, reviewer.strip(), review_reason.strip(), at.isoformat()),
        )
        audit.record(conn, reviewer.strip(), f"override.{_VERB[status]}", override_id, reason=review_reason.strip(), at=at)
        return _load(conn, override_id)
