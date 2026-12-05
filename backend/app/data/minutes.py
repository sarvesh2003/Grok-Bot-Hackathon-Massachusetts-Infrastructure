"""Deterministic extraction of public comments from simulated meeting minutes."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pymupdf

from app.contracts import PublicConcern
from app.data.db import data_dir, query

MINUTES_DIR = Path("docs") / "SIMULATED_meeting_minutes"


@dataclass(frozen=True)
class MinuteComment:
    text: str
    meeting_date: str
    source_id: str


def _meeting_date(path: Path) -> str:
    match = re.search(r"(\d{4}-\d{2}-\d{2})", path.name)
    return match.group(1) if match else "unknown-date"


def _pdf_text(path: Path) -> str:
    doc = pymupdf.open(path)
    try:
        return "\n".join(page.get_text() for page in doc)
    finally:
        doc.close()


def _public_comment_section(text: str) -> str | None:
    match = re.search(r"3\.\s+Public comment\s*(.*?)(?:\n\s*4\.\s+Votes|\Z)", text, re.IGNORECASE | re.DOTALL)
    return match.group(1) if match else None


def _bullet_comments(section: str) -> list[str]:
    comments: list[str] = []
    current: list[str] = []
    for raw_line in section.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("•"):
            if current:
                comments.append(" ".join(current))
            current = [line.removeprefix("•").strip()]
        elif current:
            current.append(line)
    if current:
        comments.append(" ".join(current))
    return [re.sub(r"\s+", " ", comment).strip() for comment in comments if comment.strip()]


def extract_minute_comments(directory: Path) -> list[MinuteComment]:
    comments: list[MinuteComment] = []
    if not directory.exists():
        return comments
    for path in sorted(directory.glob("*.pdf")):
        section = _public_comment_section(_pdf_text(path))
        if not section:
            continue
        for text in _bullet_comments(section):
            comments.append(MinuteComment(text=text, meeting_date=_meeting_date(path), source_id=path.name))
    return comments


def _building_matches() -> list[tuple[str, str]]:
    rows = query("SELECT BUILDING_ID, SCHOOL_NAME_BUILDBPS FROM derived_school_buildings ORDER BY BUILDING_ID")
    return [(str(row["BUILDING_ID"]), str(row["SCHOOL_NAME_BUILDBPS"]).casefold()) for row in rows]


def _mentions(folded_text: str, folded_name: str, folded_names: list[str]) -> bool:
    """True if the text names this building, not only a longer name that contains it."""

    longer = [name for name in folded_names if folded_name in name and name != folded_name]
    for name in sorted(longer, key=len, reverse=True):
        folded_text = folded_text.replace(name, " ")
    return bool(folded_name) and folded_name in folded_text


def _match_building(text: str, buildings: list[tuple[str, str]]) -> str | None:
    folded = text.casefold()
    names = [name for _, name in buildings]
    matches = [(len(name), building_id) for building_id, name in buildings if _mentions(folded, name, names)]
    return max(matches)[1] if matches else None


def list_public_concerns() -> list[PublicConcern]:
    """Group identical public-comment bullets across minutes.

    This is intentionally generic: no school-specific text or demo case is
    hardcoded. Repeated statements become repeated concerns only because they
    appear repeatedly in the source PDFs.
    """

    directory = data_dir() / MINUTES_DIR
    comments = extract_minute_comments(directory)
    buildings = _building_matches()
    grouped: dict[str, list[MinuteComment]] = {}
    for comment in comments:
        grouped.setdefault(comment.text, []).append(comment)

    concerns: list[PublicConcern] = []
    for text, occurrences in grouped.items():
        ordered = sorted(occurrences, key=lambda item: (item.meeting_date, item.source_id))
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
        concerns.append(
            PublicConcern(
                id=f"pc-{digest}",
                building_id=_match_building(text, buildings),
                text=text,
                meeting_dates=[item.meeting_date for item in ordered],
                times_raised=len(ordered),
                source_ids=[item.source_id for item in ordered],
            )
        )
    return sorted(concerns, key=lambda item: (-item.times_raised, item.meeting_dates[0], item.id))


@dataclass(frozen=True)
class MinuteMention:
    """A bullet in meeting minutes, with its source page."""

    text: str
    meeting_date: str
    source_id: str
    page: int


def _all_bullets(text: str) -> list[str]:
    """Extract bullet items from a full page without pulling in later headings."""

    bullets: list[str] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            bullets.append(re.sub(r"\s+", " ", " ".join(current)).strip())
            current.clear()

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("•"):
            flush()
            current = [line.removeprefix("•").strip()]
        elif re.match(r"^\d+\.\s+", line):
            flush()
        elif current:
            current.append(line)
    flush()
    return [bullet for bullet in bullets if bullet]


@lru_cache(maxsize=4)
def extract_minute_bullets(directory: Path) -> tuple[MinuteMention, ...]:
    """Bullets from every minutes PDF. Cached: source documents are immutable."""

    mentions: list[MinuteMention] = []
    if not directory.exists():
        return ()
    for path in sorted(directory.glob("*.pdf")):
        doc = pymupdf.open(path)
        try:
            for page_index, page in enumerate(doc, start=1):
                for text in _all_bullets(page.get_text()):
                    mentions.append(
                        MinuteMention(
                            text=text,
                            meeting_date=_meeting_date(path),
                            source_id=path.name,
                            page=page_index,
                        )
                    )
        finally:
            doc.close()
    return tuple(mentions)


def find_minutes_mentions(building_name: str, terms: list[str]) -> list[MinuteMention]:
    """Find minutes bullets mentioning both a building and any system-related term."""

    folded_name = building_name.casefold()
    folded_terms = [term.casefold() for term in terms if term]
    names = [name for _, name in _building_matches()]
    mentions = []
    for mention in extract_minute_bullets(data_dir() / MINUTES_DIR):
        folded = mention.text.casefold()
        if _mentions(folded, folded_name, names) and any(term in folded for term in folded_terms):
            mentions.append(mention)
    return mentions
