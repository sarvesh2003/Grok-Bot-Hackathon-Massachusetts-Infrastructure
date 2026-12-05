"""SQLite connection and conversion helpers for schools data."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class DataUnavailableError(RuntimeError):
    """The organizers' data checkout is missing or incomplete."""


def data_dir() -> Path:
    configured = os.environ.get("GROKATHON_DATA")
    if configured:
        return Path(configured).expanduser().resolve()
    repo_root = Path(__file__).resolve().parents[3]
    return (repo_root.parent / "Grokathon" / "data" / "schools").resolve()


def db_path() -> Path:
    path = data_dir() / "schools.sqlite"
    if not path.exists():
        raise DataUnavailableError(
            f"schools.sqlite not found at {path}. Set GROKATHON_DATA to the Grokathon data/schools directory."
        )
    return path


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Open a short-lived read-only connection.

    SQLite connections are not shared across FastAPI worker threads; a fresh
    connection per operation is cheap at this data size and avoids mutation.
    """

    path = db_path()
    uri = f"file:{path}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def query(sql: str, params: tuple[object, ...] = ()) -> list[sqlite3.Row]:
    with connect() as conn:
        return list(conn.execute(sql, params).fetchall())


def query_one(sql: str, params: tuple[object, ...] = ()) -> sqlite3.Row | None:
    with connect() as conn:
        return conn.execute(sql, params).fetchone()


def clean_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def parse_float(value: object) -> float | None:
    """Parse SQLite's text-encoded numerics; missing stays missing."""

    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("$", "").replace(",", "")
    if not text or text.lower() in {"na", "n/a", "null", "none", "missing"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_int(value: object) -> int | None:
    number = parse_float(value)
    return None if number is None else int(number)
