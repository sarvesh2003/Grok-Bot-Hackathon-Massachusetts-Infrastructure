"""Audit log: one AuditEvent per mutation, written in the mutation's own transaction."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime
from typing import Optional

from app.contracts import AuditEvent
from app.governance.db import connect, now

#: Actors that are never a person. Approvals and reviews refuse them.
NON_HUMAN_ACTORS = {"agent", "system", "grok", "grok bot", "grok_bot", "mcp", "model", "llm", "ai", "script", "tool"}


def is_human(name: Optional[str]) -> bool:
    return bool(name and name.strip()) and name.strip().lower() not in NON_HUMAN_ACTORS


def record(
    conn: sqlite3.Connection,
    actor: str,
    action: str,
    target_id: str,
    reason: Optional[str] = None,
    snapshot_id: Optional[str] = None,
    at: Optional[datetime] = None,
) -> AuditEvent:
    ev = AuditEvent(
        id=f"aud-{uuid.uuid4().hex[:12]}",
        actor=actor,
        action=action,
        target_id=target_id,
        reason=reason,
        snapshot_id=snapshot_id,
        at=at or now(),
    )
    conn.execute(
        "INSERT INTO audit (id, actor, action, target_id, reason, snapshot_id, at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (ev.id, ev.actor, ev.action, ev.target_id, ev.reason, ev.snapshot_id, ev.at.isoformat()),
    )
    return ev


def list_audit(target_id: Optional[str] = None) -> list[AuditEvent]:
    """Newest first."""
    sql = "SELECT * FROM audit"
    params: tuple = ()
    if target_id:
        sql += " WHERE target_id = ?"
        params = (target_id,)
    sql += " ORDER BY seq DESC"
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [
        AuditEvent(
            id=r["id"], actor=r["actor"], action=r["action"], target_id=r["target_id"], reason=r["reason"],
            snapshot_id=r["snapshot_id"], at=datetime.fromisoformat(r["at"]),
        )
        for r in rows
    ]
