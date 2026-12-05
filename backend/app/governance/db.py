"""The app's own SQLite store for governance state (never schools.sqlite).

Path: env SCHOOLIMPACT_APP_DB, default ~/.schoolimpact/app.sqlite (outside the repo).
Every table is append-only: proposals, reviews, snapshots, decisions and audit
events are inserted, never updated or deleted. An override's current status is its
latest review, or its initial status (proposed / escalated) if it has none.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

RAW_SNAPSHOT_ID = "snap-raw"

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS proposals (
    id TEXT PRIMARY KEY,
    building_id TEXT NOT NULL,
    system TEXT NOT NULL,
    body TEXT NOT NULL,            -- OverrideProposal JSON as registered (without review fields)
    initial_status TEXT NOT NULL,  -- proposed | escalated
    registered_by TEXT NOT NULL,
    registered_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    override_id TEXT NOT NULL REFERENCES proposals(id),
    status TEXT NOT NULL,
    reviewer TEXT NOT NULL,
    reason TEXT NOT NULL,
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS snapshots (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT UNIQUE NOT NULL,
    parent_id TEXT,
    accepted_override_ids TEXT NOT NULL,  -- JSON list
    overrides TEXT NOT NULL,              -- JSON list of OverrideProposal, frozen at creation
    created_at TEXT NOT NULL,
    note TEXT
);
CREATE TABLE IF NOT EXISTS decisions (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT UNIQUE NOT NULL,
    body TEXT NOT NULL                    -- DecisionRecord JSON
);
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT UNIQUE NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target_id TEXT NOT NULL,
    reason TEXT,
    snapshot_id TEXT,
    at TEXT NOT NULL
);
"""


def now() -> datetime:
    return datetime.now(timezone.utc)


def db_path() -> Path:
    configured = os.environ.get("SCHOOLIMPACT_APP_DB")
    if configured:
        return Path(configured)
    return Path.home() / ".schoolimpact" / "app.sqlite"


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """One transaction: commits on success, rolls back on any error. Serialized."""
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        try:
            conn.executescript(SCHEMA)
            conn.execute(
                "INSERT OR IGNORE INTO snapshots (id, parent_id, accepted_override_ids, overrides, created_at, note) "
                "VALUES (?, NULL, '[]', '[]', ?, 'Original records, no overrides')",
                (RAW_SNAPSHOT_ID, now().isoformat()),
            )
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()
