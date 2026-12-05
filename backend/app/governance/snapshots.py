"""PlanningSnapshot versioning. A snapshot is the original records plus the overrides
accepted at the moment it was created; it stores a frozen copy of those overrides so
a plan made on it can always be reproduced. Source rows are never edited."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Optional

from app.contracts import OverrideProposal, PlanningSnapshot, ReviewStatus
from app.governance import audit
from app.governance.db import RAW_SNAPSHOT_ID, connect, now
from app.governance.overrides import _load


def _row_to_snapshot(r) -> PlanningSnapshot:
    return PlanningSnapshot(
        id=r["id"],
        parent_id=r["parent_id"],
        accepted_override_ids=json.loads(r["accepted_override_ids"]),
        created_at=datetime.fromisoformat(r["created_at"]),
        note=r["note"],
    )


def list_snapshots() -> list[PlanningSnapshot]:
    with connect() as conn:
        return [_row_to_snapshot(r) for r in conn.execute("SELECT * FROM snapshots ORDER BY seq").fetchall()]


def get_snapshot(snapshot_id: str) -> PlanningSnapshot:
    with connect() as conn:
        r = conn.execute("SELECT * FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()
    if r is None:
        raise KeyError(snapshot_id)
    return _row_to_snapshot(r)


def create_snapshot(parent_id: Optional[str] = None, note: Optional[str] = None, actor: str = "ui") -> PlanningSnapshot:
    """New snapshot carrying every currently accepted override."""
    parent_id = parent_id or RAW_SNAPSHOT_ID
    with connect() as conn:
        if conn.execute("SELECT 1 FROM snapshots WHERE id = ?", (parent_id,)).fetchone() is None:
            raise KeyError(parent_id)
        ids = [r["id"] for r in conn.execute("SELECT id FROM proposals ORDER BY registered_at, id").fetchall()]
        accepted = [p for p in (_load(conn, i) for i in ids) if p.status == ReviewStatus.ACCEPTED]
        n = conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]
        sid = f"snap-rev-{n}"
        at = now()
        conn.execute(
            "INSERT INTO snapshots (id, parent_id, accepted_override_ids, overrides, created_at, note) VALUES (?, ?, ?, ?, ?, ?)",
            (
                sid,
                parent_id,
                json.dumps([p.id for p in accepted]),
                json.dumps([p.model_dump(mode="json") for p in accepted]),
                at.isoformat(),
                note,
            ),
        )
        audit.record(
            conn, actor, "snapshot.create", sid,
            reason=f"{len(accepted)} accepted override(s): {', '.join(p.id for p in accepted) or 'none'}",
            snapshot_id=sid, at=at,
        )
        r = conn.execute("SELECT * FROM snapshots WHERE id = ?", (sid,)).fetchone()
    return _row_to_snapshot(r)


def accepted_overrides(snapshot_id: str) -> list[OverrideProposal]:
    """The overrides a snapshot carries, as they were when it was created. KeyError if unknown."""
    with connect() as conn:
        r = conn.execute("SELECT overrides FROM snapshots WHERE id = ?", (snapshot_id,)).fetchone()
    if r is None:
        raise KeyError(snapshot_id)
    return [OverrideProposal(**o) for o in json.loads(r["overrides"])]
