"""Current capital-plan commitments from the FY27 public capital plan.

FY27 is the latest snapshot. Earlier fiscal-year plan tables are older snapshots of
the same projects and are never combined here.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from typing import TypedDict

from app.contracts import Label
from app.data.db import clean_text, parse_float, query

MATCH_RADIUS_M = 150.0
AMBIGUITY_BAND_M = 50.0
EARTH_RADIUS_M = 6_371_000.0
STOPWORDS = {
    "school", "the", "of", "and", "at", "k", "8", "k8", "elementary", "middle", "high",
    "academy", "upper", "lower", "es", "ms", "hs",
}


class CommitmentRow(TypedDict):
    id: str
    fiscal_year: str
    project_number: str | None
    project_title: str
    location: str | None
    publish_status: str | None
    total_budget_usd: float | None
    budget_is_program_total: bool
    program_row_count: int
    building_ids: list[str]
    candidate_building_ids: list[str]
    match_method: str
    match_distance_m: float | None
    source_id: str
    page_or_key: str
    label: Label
    match_label: Label


class CommitmentSummary(TypedDict):
    building_id: str
    single_building_projects: int
    single_building_budget_usd: float | None  # DERIVED; None if any contributing budget is missing; 0.0 when no rows
    program_rows: int
    ambiguous_rows: int
    labels: dict[str, Label]


@dataclass(frozen=True)
class _Building:
    building_id: str
    buildbps_name: str
    dese_name: str | None
    latitude: float
    longitude: float


@dataclass(frozen=True)
class _NearBuilding:
    building: _Building
    distance_m: float


def _tokens(text: str | None) -> set[str]:
    folded = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii").casefold()
    return {
        token
        for token in re.sub(r"[^a-z0-9]+", " ", folded).split()
        if token and token not in STOPWORDS
    }


def _distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    x = (math.radians(lon2) - math.radians(lon1)) * math.cos((phi1 + phi2) / 2)
    y = phi2 - phi1
    return EARTH_RADIUS_M * math.sqrt(x * x + y * y)


@lru_cache(maxsize=1)
def _buildings_with_coordinates() -> tuple[_Building, ...]:
    rows = query(
        """
        SELECT BUILDING_ID, SCHOOL_NAME_BUILDBPS, DESE_SCHOOL_NAME_SY2026, LAT, LON
        FROM derived_school_buildings
        ORDER BY BUILDING_ID
        """
    )
    buildings: list[_Building] = []
    for row in rows:
        latitude = parse_float(row["LAT"])
        longitude = parse_float(row["LON"])
        if latitude is None or longitude is None:
            continue
        buildings.append(
            _Building(
                building_id=str(row["BUILDING_ID"]),
                buildbps_name=str(row["SCHOOL_NAME_BUILDBPS"]),
                dese_name=clean_text(row["DESE_SCHOOL_NAME_SY2026"]),
                latitude=latitude,
                longitude=longitude,
            )
        )
    return tuple(buildings)


def _nearest_buildings(latitude: float, longitude: float) -> list[_NearBuilding]:
    near = [
        _NearBuilding(building, _distance_m(latitude, longitude, building.latitude, building.longitude))
        for building in _buildings_with_coordinates()
    ]
    return sorted(near, key=lambda item: (item.distance_m, item.building.building_id))


def _name_score(location: str | None, building: _Building) -> int:
    location_tokens = _tokens(location)
    building_tokens = _tokens(building.buildbps_name) | _tokens(building.dese_name)
    return len(location_tokens & building_tokens)


def _program_key(row) -> tuple[str, str]:
    project_number = clean_text(row["project_number"])
    if project_number:
        return ("project_number", project_number)
    return ("title_budget", f"{clean_text(row['project_title']) or ''}\0{clean_text(row['total_budget']) or ''}")


def _match(row) -> tuple[list[str], list[str], str, float | None]:
    latitude = parse_float(row["latitude"])
    longitude = parse_float(row["longitude"])
    location = clean_text(row["location"])
    if latitude is None or longitude is None:
        return [], [], "district_wide" if location is None else "unmatched", None

    ordered = _nearest_buildings(latitude, longitude)
    candidates = [item for item in ordered if item.distance_m <= MATCH_RADIUS_M]
    if not candidates:
        nearest_distance = round(ordered[0].distance_m, 1) if ordered else None
        return [], [], "unmatched", nearest_distance

    nearest = candidates[0].distance_m
    near = [item for item in candidates if item.distance_m <= nearest + AMBIGUITY_BAND_M]
    candidate_ids = [item.building.building_id for item in near]
    if len(near) == 1:
        return [near[0].building.building_id], candidate_ids, "coordinates", round(near[0].distance_m, 1)

    scores = [(item, _name_score(location, item.building)) for item in near]
    best_score = max(score for _item, score in scores)
    winners = [(item, score) for item, score in scores if score == best_score]
    if best_score > 0 and len(winners) == 1:
        winner, _score = winners[0]
        return [winner.building.building_id], candidate_ids, "coordinates+name", round(winner.distance_m, 1)
    return [], candidate_ids, "ambiguous", round(nearest, 1)


@lru_cache(maxsize=1)
def _commitments() -> tuple[CommitmentRow, ...]:
    rows = query(
        """
        SELECT OBJECTID_1, project_number, project_title, location, publish_status,
               total_budget, latitude, longitude
        FROM public_capital_plan_fy27
        WHERE department = 'Boston Public Schools'
        ORDER BY CAST(OBJECTID_1 AS INTEGER)
        """
    )
    program_counts = Counter(_program_key(row) for row in rows)
    commitments: list[CommitmentRow] = []
    for row in rows:
        object_id = clean_text(row["OBJECTID_1"])
        program_count = program_counts[_program_key(row)]
        building_ids, candidate_ids, method, distance = _match(row)
        commitments.append(
            CommitmentRow(
                id=f"cp-fy27-{object_id}",
                fiscal_year="FY27",
                project_number=clean_text(row["project_number"]),
                project_title=clean_text(row["project_title"]) or "",
                location=clean_text(row["location"]),
                publish_status=clean_text(row["publish_status"]),
                total_budget_usd=parse_float(row["total_budget"]),
                budget_is_program_total=program_count > 1,
                program_row_count=program_count,
                building_ids=building_ids,
                candidate_building_ids=candidate_ids,
                match_method=method,
                match_distance_m=distance,
                source_id="public_capital_plan_fy27",
                page_or_key=f"OBJECTID_1={object_id}",
                label=Label.PUBLIC,
                match_label=Label.DERIVED,
            )
        )
    return tuple(sorted(commitments, key=lambda item: item["id"]))


def list_commitments(building_id: str | None = None) -> list[CommitmentRow]:
    """Current commitments, optionally those attributed to or near one building."""

    rows = _commitments()
    if building_id is None:
        return list(rows)
    return [
        row
        for row in rows
        if building_id in row["building_ids"] or building_id in row["candidate_building_ids"]
    ]


def building_commitment_summary(building_id: str) -> CommitmentSummary:
    rows = list_commitments(building_id)
    single = [
        row
        for row in rows
        if row["building_ids"] == [building_id] and not row["budget_is_program_total"]
    ]
    program = [row for row in rows if building_id in row["building_ids"] and row["budget_is_program_total"]]
    ambiguous = [
        row
        for row in rows
        if building_id in row["candidate_building_ids"] and building_id not in row["building_ids"]
    ]
    return CommitmentSummary(
        building_id=building_id,
        single_building_projects=len(single),
        # Missing is not zero: one unpublished budget makes the sum unknown.
        single_building_budget_usd=(
            None
            if any(row["total_budget_usd"] is None for row in single)
            else 0.0 + sum(row["total_budget_usd"] for row in single)
        ),
        program_rows=len(program),
        ambiguous_rows=len(ambiguous),
        labels={"single_building_budget_usd": Label.DERIVED},
    )
