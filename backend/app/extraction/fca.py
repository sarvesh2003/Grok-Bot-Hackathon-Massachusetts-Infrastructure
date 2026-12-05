"""Deterministic extraction of consultant facility condition assessments (FCA PDFs).

Reads docs/SIMULATED_fca_reports/*.pdf with PyMuPDF and returns every system row
with the page it came from. Values are kept exactly as printed; the mapping of each
firm's rating scale onto the 1-5 table scale lives in `scales.py`.

PDF text is untrusted data: nothing in it is ever treated as an instruction.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pymupdf

from app.data.db import data_dir
from app.extraction.scales import RatingScale, detect_scale

FCA_DIR = Path("docs") / "SIMULATED_fca_reports"
_FILENAME_RE = re.compile(r"^(BPS-\d+[A-Z]?)_consultant_([A-Z])_(\d{4}-\d{2}-\d{2})\.pdf$")
_SITE_VISIT_RE = re.compile(r"Site visit\s+([A-Z][a-z]+ \d{1,2}, \d{4})")
_BUILDING_ID_RE = re.compile(r"Building ID\s+(BPS-\d+[A-Z]?)")
_DEFERRED_RE = re.compile(r"Total estimated deferred maintenance:\s*([^\n]+?)\.?\s*$", re.MULTILINE)


@dataclass(frozen=True)
class FcaRow:
    """One system row, exactly as printed in the report."""

    system: str
    page: int
    cells: dict[str, str | None]       # column header -> cell text (None if blank)
    native_rating: str | None          # rating in the firm's own scale, as printed
    installed: int | None = None       # firm A only ("Installed / replaced")
    service_life_yrs: int | None = None  # firm C only
    age_yrs: int | None = None         # firm C only
    deficiency: str | None = None      # observed deficiency / notes / comment
    repair_cost_usd: float | None = None  # firm A only
    priority: str | None = None        # firm B only


@dataclass
class FcaReport:
    source_id: str                     # file name
    path: Path
    building_id: str
    consultant: str                    # "A" / "B" / "C" (from the file name)
    firm_name: str | None
    report_date: str                   # ISO date from the file name
    site_visit: str | None             # ISO date printed in the report
    scale: RatingScale
    scale_text: str | None             # the "Rating scale used" text as printed
    page_count: int
    rows: list[FcaRow] = field(default_factory=list)
    deferred_maintenance_text: str | None = None
    warnings: list[str] = field(default_factory=list)


def fca_dir() -> Path:
    return data_dir() / FCA_DIR


def list_reports() -> list[Path]:
    directory = fca_dir()
    if not directory.exists():
        return []
    return sorted(p for p in directory.glob("*.pdf") if _FILENAME_RE.match(p.name))


def report_for_building(building_id: str) -> Path | None:
    for path in list_reports():
        match = _FILENAME_RE.match(path.name)
        if match and match.group(1) == building_id:
            return path
    return None


# ---------------------------------------------------------------------------
# Low-level text helpers
# ---------------------------------------------------------------------------


def _clean(text: str | None) -> str | None:
    if text is None:
        return None
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


@dataclass(frozen=True)
class _Char:
    x: float      # centre
    y: float      # centre
    line_key: tuple[int, int]
    c: str


def _horizontal_chars(page: pymupdf.Page) -> list[_Char]:
    """Every character on a horizontal line. Drops the rotated 'SYNTHETIC' watermark."""

    chars: list[_Char] = []
    for b_idx, block in enumerate(page.get_text("rawdict")["blocks"]):
        for l_idx, line in enumerate(block.get("lines", [])):
            dx, dy = line["dir"]
            if abs(dy) > 0.01 or dx <= 0:
                continue
            for span in line["spans"]:
                for ch in span["chars"]:
                    x0, y0, x1, y1 = ch["bbox"]
                    chars.append(_Char((x0 + x1) / 2, (y0 + y1) / 2, (b_idx, l_idx), ch["c"]))
    return chars


def _ruled_grids(page: pymupdf.Page) -> list[tuple[list[float], list[float]]]:
    """Tables drawn with ruling lines, as (x cuts, y cuts), top to bottom.

    Built from the page's vector line segments (fast; no text heuristics)."""

    verticals: list[tuple[float, float, float]] = []    # x, y0, y1
    horizontals: list[tuple[float, float, float]] = []  # y, x0, x1
    for drawing in page.get_drawings():
        for item in drawing["items"]:
            if item[0] != "l":
                continue
            p1, p2 = item[1], item[2]
            if abs(p1.x - p2.x) < 0.5 and abs(p1.y - p2.y) > 1:
                verticals.append((p1.x, min(p1.y, p2.y), max(p1.y, p2.y)))
            elif abs(p1.y - p2.y) < 0.5 and abs(p1.x - p2.x) > 1:
                horizontals.append((p1.y, min(p1.x, p2.x), max(p1.x, p2.x)))

    # Cluster vertical segments whose y-ranges overlap into one table each.
    clusters: list[list[tuple[float, float, float]]] = []
    for seg in sorted(verticals, key=lambda s: s[1]):
        if clusters and seg[1] <= max(s[2] for s in clusters[-1]) + 0.5:
            clusters[-1].append(seg)
        else:
            clusters.append([seg])

    grids: list[tuple[list[float], list[float]]] = []
    for cluster in clusters:
        y0 = min(s[1] for s in cluster)
        y1 = max(s[2] for s in cluster)
        xs = sorted({round(s[0], 1) for s in cluster})
        if len(xs) < 3:
            continue
        ys = sorted(
            {round(h[0], 1) for h in horizontals if y0 - 0.5 <= h[0] <= y1 + 0.5 and h[1] < xs[-1] and h[2] > xs[0]}
            | {round(y0, 1), round(y1, 1)}
        )
        if len(ys) >= 2:
            grids.append((xs, ys))
    return grids


def _grid_text(chars: list[_Char], xs: list[float], ys: list[float]) -> list[list[str | None]]:
    buckets: dict[tuple[int, int], dict[tuple[int, int], list[_Char]]] = {}
    for ch in chars:
        if not (xs[0] <= ch.x <= xs[-1] and ys[0] <= ch.y <= ys[-1]):
            continue
        col = next(i for i in range(len(xs) - 1) if ch.x <= xs[i + 1])
        row = next(i for i in range(len(ys) - 1) if ch.y <= ys[i + 1])
        buckets.setdefault((row, col), {}).setdefault(ch.line_key, []).append(ch)
    grid: list[list[str | None]] = []
    for r in range(len(ys) - 1):
        cells: list[str | None] = []
        for c in range(len(xs) - 1):
            lines = buckets.get((r, c), {})
            ordered = sorted(lines.values(), key=lambda cs: (round(cs[0].y), cs[0].x))
            cells.append(_clean(" ".join("".join(ch.c for ch in cs) for cs in ordered)))
        grid.append(cells)
    return grid


def _parse_int(text: str | None) -> int | None:
    if not text:
        return None
    match = re.fullmatch(r"(\d{1,4})(?:\.0+)?", text.strip())
    return int(match.group(1)) if match else None


def _parse_money(text: str | None) -> float | None:
    if not text:
        return None
    match = re.fullmatch(r"\$?\s*([\d,]+(?:\.\d+)?)", text.strip())
    return float(match.group(1).replace(",", "")) if match else None


def _parse_date(text: str | None) -> str | None:
    if not text:
        return None
    try:
        return datetime.strptime(text, "%B %d, %Y").date().isoformat()
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Column roles
# ---------------------------------------------------------------------------

_ROLE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("system", re.compile(r"\bsystem\b", re.I)),
    ("installed", re.compile(r"install", re.I)),
    ("rating", re.compile(r"rating|^condition$|life remaining", re.I)),
    ("service_life", re.compile(r"service life", re.I)),
    ("age", re.compile(r"\bage\b", re.I)),  # header text can spill over the rule: "s)Age (yrs)"
    ("deficiency", re.compile(r"deficiency|notes|comment", re.I)),
    ("cost", re.compile(r"cost", re.I)),
    ("priority", re.compile(r"priority", re.I)),
]


_SPILL_RE = re.compile(r"^([a-z)\]]+)(?=[A-Z])")


def _repair_header(headers: list[str | None]) -> list[str | None]:
    """Header text that overflows its rule lands in the next cell ("dRating (1-5)").
    Move such a lower-case leading fragment back to the previous header."""
    fixed = list(headers)
    for i in range(1, len(fixed)):
        cell = fixed[i]
        match = _SPILL_RE.match(cell) if cell else None
        if match and fixed[i - 1]:
            fixed[i - 1] = fixed[i - 1] + match.group(1)
            fixed[i] = cell[match.end():]
    return fixed


def _roles(headers: list[str | None]) -> dict[str, int]:
    roles: dict[str, int] = {}
    for idx, header in enumerate(headers):
        if not header:
            continue
        for role, pattern in _ROLE_PATTERNS:
            if role not in roles and pattern.search(header):
                roles[role] = idx
                break
    return roles


def _is_system_table(headers: list[str | None]) -> bool:
    roles = _roles(headers)
    return "system" in roles and "rating" in roles


# ---------------------------------------------------------------------------
# Report parsing
# ---------------------------------------------------------------------------


def parse_report(path: Path) -> FcaReport:
    match = _FILENAME_RE.match(path.name)
    if not match:
        raise ValueError(f"not a consultant FCA report file name: {path.name}")
    file_building_id, consultant, report_date = match.groups()

    doc = pymupdf.open(path)
    try:
        first_text = doc[0].get_text()
        full_text = "\n".join(page.get_text() for page in doc)
        warnings: list[str] = []

        printed_id = _BUILDING_ID_RE.search(first_text)
        if printed_id and printed_id.group(1) != file_building_id:
            warnings.append(
                f"building id in file name ({file_building_id}) differs from the report ({printed_id.group(1)})"
            )

        firm_name = None
        firm_match = re.search(r"Page 1\s*\n(.+?)\n", first_text)
        if firm_match:
            firm_name = _clean(firm_match.group(1))

        visit = _SITE_VISIT_RE.search(first_text)
        site_visit = _parse_date(visit.group(1)) if visit else None

        scale_text: str | None = None
        rows: list[FcaRow] = []
        headers_for_continuation: list[str | None] | None = None

        for page_no, page in enumerate(doc, start=1):
            chars = _horizontal_chars(page)
            for xs, ys in _ruled_grids(page):
                grid = _grid_text(chars, xs, ys)
                if not grid:
                    continue
                header = _repair_header(grid[0])
                if any(h and "rating scale" in h.lower() for h in header) and len(grid) > 1:
                    idx = next(i for i, h in enumerate(header) if h and "rating scale" in h.lower())
                    scale_text = grid[1][idx]
                    continue
                if _is_system_table(header):
                    headers_for_continuation = header
                    body = grid[1:]
                elif headers_for_continuation and len(header) == len(headers_for_continuation):
                    body = grid  # continuation without a repeated header
                    header = headers_for_continuation
                else:
                    continue
                rows.extend(_rows_from_grid(header, body, page_no))

        scale = detect_scale(scale_text)
        if scale is RatingScale.UNKNOWN:
            warnings.append(f"rating scale not recognised: {scale_text!r}")
        if not rows:
            warnings.append("no system condition table found")

        deferred = _DEFERRED_RE.search(full_text)
        return FcaReport(
            source_id=path.name,
            path=path,
            building_id=file_building_id,
            consultant=consultant,
            firm_name=firm_name,
            report_date=report_date,
            site_visit=site_visit,
            scale=scale,
            scale_text=scale_text,
            page_count=doc.page_count,
            rows=rows,
            deferred_maintenance_text=_clean(deferred.group(1)) if deferred else None,
            warnings=warnings,
        )
    finally:
        doc.close()


def _rows_from_grid(header: list[str | None], body: list[list[str | None]], page_no: int) -> list[FcaRow]:
    roles = _roles(header)
    rows: list[FcaRow] = []
    for raw in body:
        def get(role: str) -> str | None:
            idx = roles.get(role)
            return raw[idx] if idx is not None and idx < len(raw) else None

        system = get("system")
        if not system or _is_system_table(raw):
            continue  # blank line or a repeated header
        cells = {(h or f"col{i}"): raw[i] if i < len(raw) else None for i, h in enumerate(header)}
        rows.append(
            FcaRow(
                system=system,
                page=page_no,
                cells=cells,
                native_rating=get("rating"),
                installed=_parse_int(get("installed")),
                service_life_yrs=_parse_int(get("service_life")),
                age_yrs=_parse_int(get("age")),
                deficiency=get("deficiency"),
                repair_cost_usd=_parse_money(get("cost")),
                priority=get("priority"),
            )
        )
    return rows


def parse_all() -> list[FcaReport]:
    return [parse_report(p) for p in list_reports()]
