"""Final plan approval (DecisionRecord). Created only by an explicit staff action in
the UI (POST /api/decisions). A new approval supersedes the previous one; nothing is
edited."""

from __future__ import annotations

import json
import uuid
from typing import Optional

from app.contracts import DecisionRecord, SolverStatus
from app.governance import audit
from app.governance.db import connect, now


def _portfolio_run(portfolio_id: str):
    from app.optimizer import portfolio_service  # Person 2

    run = portfolio_service.get_run(portfolio_id)
    if run is None:
        raise KeyError(portfolio_id)
    return run


def list_decisions() -> list[DecisionRecord]:
    """Newest first."""
    with connect() as conn:
        rows = conn.execute("SELECT body FROM decisions ORDER BY seq DESC").fetchall()
    return [DecisionRecord(**json.loads(r["body"])) for r in rows]


def latest_decision(portfolio_id: Optional[str] = None) -> Optional[DecisionRecord]:
    for d in list_decisions():
        if portfolio_id is None or d.portfolio_id == portfolio_id:
            return d
    return None


def create_decision(portfolio_id: str, snapshot_id: str, approved_by: str, reason: str) -> DecisionRecord:
    if not audit.is_human(approved_by):
        raise ValueError("plan approval needs a named staff member; agents and tools cannot approve")
    if not (reason and reason.strip()):
        raise ValueError("plan approval needs a reason")
    run = _portfolio_run(portfolio_id)
    res = run.result
    if res.request.snapshot_id != snapshot_id:
        raise ValueError(f"portfolio {portfolio_id} was planned on snapshot {res.request.snapshot_id}, not {snapshot_id}")
    if res.solver_status not in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE):
        raise ValueError(f"portfolio {portfolio_id} is {res.solver_status.value}; only a feasible plan can be approved")
    if not run.check.ok:
        raise ValueError(f"portfolio {portfolio_id} failed the independent check; it cannot be approved")
    with connect() as conn:
        if conn.execute("SELECT 1 FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone() is None:
            raise KeyError(snapshot_id)
        prev = conn.execute("SELECT id FROM decisions ORDER BY seq DESC LIMIT 1").fetchone()
        at = now()
        d = DecisionRecord(
            id=f"dec-{uuid.uuid4().hex[:12]}",
            portfolio_id=portfolio_id,
            snapshot_id=snapshot_id,
            approved_by=approved_by.strip(),
            approved_at=at,
            reason=reason.strip(),
            supersedes_id=prev["id"] if prev else None,
        )
        conn.execute("INSERT INTO decisions (id, body) VALUES (?, ?)", (d.id, d.model_dump_json()))
        audit.record(conn, d.approved_by, "plan.approve", portfolio_id, reason=d.reason, snapshot_id=snapshot_id, at=at)
        if prev:
            audit.record(conn, d.approved_by, "plan.supersede", prev["id"], reason=f"superseded by {d.id}",
                         snapshot_id=snapshot_id, at=at)
    return d
