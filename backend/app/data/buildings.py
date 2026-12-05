"""Building profiles, system conditions, ticket signals, and planning cohort."""

from __future__ import annotations

import sqlite3

from app.contracts import PLANNING_STATUS, BuildingProfile, Label, SystemCondition, TicketSignal
from app.data.db import clean_text, parse_float, parse_int, query, query_one

BUILDBPS_FIELDS = {
    "boilers": "SMMA_FA_Boilers",
    "heating_distribution": "SMMA_FA_Heating_Distribution_Systems",
    "roof_membrane": "SMMA_FA_Roof_Membrane",
    "overall_building": "SMMA_FA_Overall_Building_Condition",
}

PROFILE_LABELS = {
    "building_id": Label.DERIVED,
    "name": Label.PUBLIC,
    "neighborhood": Label.PUBLIC,
    "year_built": Label.PUBLIC,
    "total_gsf": Label.PUBLIC,
    "status": Label.SIMULATED,
    "enrollment_sy2026": Label.PUBLIC,
    "design_capacity": Label.SIMULATED,
    "utilization": Label.DERIVED,
    "low_income_pct": Label.PUBLIC,
    "shares_enrollment_with": Label.DERIVED,
    "buildbps_2015": Label.PUBLIC,
    "systems": Label.SIMULATED,
    "ticket_signals": Label.SIMULATED,
    "emergency_tickets_total": Label.SIMULATED,
    "lat": Label.PUBLIC,
    "lon": Label.PUBLIC,
}


def planning_building_ids() -> list[str]:
    """Buildings eligible for capital planning: occupied schools only."""

    rows = query(
        """
        SELECT BUILDING_ID
        FROM simulated_building_attributes
        WHERE BUILDING_STATUS_SIM = ?
        ORDER BY BUILDING_ID
        """,
        (PLANNING_STATUS,),
    )
    return [str(row["BUILDING_ID"]) for row in rows]


def _enrollment_shares() -> dict[str, list[str]]:
    rows = query(
        """
        SELECT BUILDING_ID, DESE_SCHOOL_CODE
        FROM derived_school_buildings
        WHERE DESE_SCHOOL_CODE IS NOT NULL AND TRIM(DESE_SCHOOL_CODE) <> ''
        ORDER BY BUILDING_ID
        """
    )
    by_code: dict[str, list[str]] = {}
    for row in rows:
        by_code.setdefault(str(row["DESE_SCHOOL_CODE"]), []).append(str(row["BUILDING_ID"]))
    return {
        building_id: [other for other in members if other != building_id]
        for members in by_code.values()
        if len(members) > 1
        for building_id in members
    }


def _buildbps_ratings() -> dict[str, dict[str, str | None]]:
    columns = ", ".join(BUILDBPS_FIELDS.values())
    rows = query(f'SELECT SMMA_Identifier, {columns} FROM "public_schools_buildbps_2015-16"')
    ratings: dict[str, dict[str, str | None]] = {}
    for row in rows:
        values = {label: clean_text(row[column]) for label, column in BUILDBPS_FIELDS.items()}
        key = clean_text(row["SMMA_Identifier"])
        if key:
            ratings[key] = values
            if key.isdigit():
                ratings.setdefault(str(int(key)), values)
    return ratings


def _emergency_counts() -> dict[str, int]:
    rows = query(
        """
        SELECT BUILDING_ID, COUNT(*) AS n
        FROM simulated_work_orders
        WHERE PRIORITY = 'Emergency'
        GROUP BY BUILDING_ID
        """
    )
    return {str(row["BUILDING_ID"]): int(row["n"]) for row in rows}


def _system_conditions(building_id: str) -> list[SystemCondition]:
    rows = query(
        """
        SELECT SYSTEM, SYSTEM_GROUP, CONDITION_1_TO_5, CONDITION_LABEL,
               INSTALL_OR_LAST_REPLACED, EXPECTED_LIFE_YRS, DEFICIENCY,
               REPAIR_COST_USD, REPLACEMENT_COST_USD, URGENCY, ASSESSED_BY
        FROM simulated_building_systems
        WHERE BUILDING_ID = ?
        ORDER BY SYSTEM_GROUP, SYSTEM
        """,
        (building_id,),
    )
    return [
        SystemCondition(
            system=str(row["SYSTEM"]),
            system_group=str(row["SYSTEM_GROUP"]),
            condition=parse_int(row["CONDITION_1_TO_5"]),
            condition_label=clean_text(row["CONDITION_LABEL"]),
            installed=parse_int(row["INSTALL_OR_LAST_REPLACED"]),
            expected_life_yrs=parse_int(row["EXPECTED_LIFE_YRS"]),
            deficiency=clean_text(row["DEFICIENCY"]),
            repair_cost_usd=parse_float(row["REPAIR_COST_USD"]),
            replacement_cost_usd=parse_float(row["REPLACEMENT_COST_USD"]),
            urgency=clean_text(row["URGENCY"]),
            assessed_by=clean_text(row["ASSESSED_BY"]),
        )
        for row in rows
    ]


def _ticket_signals(building_id: str) -> list[TicketSignal]:
    rows = query(
        """
        SELECT DESCRIPTION, TRADE, COUNT(*) AS n,
               SUM(PRIORITY = 'Emergency') AS emergency_n,
               MIN(DATE_OPENED) AS first_opened, MAX(DATE_OPENED) AS last_opened,
               GROUP_CONCAT(WORK_ORDER_ID) AS example_ids
        FROM simulated_work_orders
        WHERE BUILDING_ID = ?
        GROUP BY DESCRIPTION, TRADE
        ORDER BY n DESC, DESCRIPTION, TRADE
        LIMIT 8
        """,
        (building_id,),
    )
    return [
        TicketSignal(
            pattern=str(row["DESCRIPTION"]),
            trade=str(row["TRADE"]),
            count=int(row["n"]),
            emergency_count=int(row["emergency_n"] or 0),
            first_opened=clean_text(row["first_opened"]),
            last_opened=clean_text(row["last_opened"]),
            example_ids=(clean_text(row["example_ids"]) or "").split(",")[:3],
        )
        for row in rows
    ]


def _labels(row: sqlite3.Row) -> dict[str, Label]:
    labels = dict(PROFILE_LABELS)
    if (clean_text(row["YEAR_BUILT_IS_SIMULATED"]) or "").casefold() == "true":
        labels["year_built"] = Label.SIMULATED
    return labels


def _profile_from_row(
    row: sqlite3.Row,
    shares: dict[str, list[str]],
    buildbps: dict[str, dict[str, str | None]],
    emergency: dict[str, int],
    include_details: bool,
) -> BuildingProfile:
    building_id = str(row["BUILDING_ID"])
    enrollment = parse_int(row["ENROLLMENT_SY2026"])
    capacity = parse_int(row["DESIGN_CAPACITY_SIM"])
    key = building_id.removeprefix("BPS-")
    return BuildingProfile(
        building_id=building_id,
        name=str(row["SCHOOL_NAME_BUILDBPS"]),
        neighborhood=clean_text(row["NEIGHBORHOOD"]),
        year_built=parse_int(row["YEAR_BUILT"]),
        total_gsf=parse_float(row["TOTAL_GSF"]),
        status=clean_text(row["BUILDING_STATUS_SIM"]),
        enrollment_sy2026=enrollment,
        design_capacity=capacity,
        utilization=round(enrollment / capacity, 3) if enrollment is not None and capacity not in (None, 0) else None,
        low_income_pct=parse_float(row["LOW_INCOME_PCT_SY2026"]),
        shares_enrollment_with=shares.get(building_id, []),
        buildbps_2015=buildbps.get(key, {}),
        systems=_system_conditions(building_id) if include_details else [],
        ticket_signals=_ticket_signals(building_id) if include_details else [],
        emergency_tickets_total=emergency.get(building_id, 0),
        labels=_labels(row),
        lat=parse_float(row["LAT"]),
        lon=parse_float(row["LON"]),
    )


def _building_rows() -> list[sqlite3.Row]:
    return query(
        """
        SELECT b.BUILDING_ID, b.SCHOOL_NAME_BUILDBPS, b.NEIGHBORHOOD, b.YEAR_BUILT,
               b.TOTAL_GSF, b.ENROLLMENT_SY2026, b.LOW_INCOME_PCT_SY2026,
               b.DESE_SCHOOL_CODE, b.LAT, b.LON, a.DESIGN_CAPACITY_SIM, a.BUILDING_STATUS_SIM,
               a.YEAR_BUILT_IS_SIMULATED
        FROM derived_school_buildings b
        LEFT JOIN simulated_building_attributes a USING (BUILDING_ID)
        ORDER BY b.BUILDING_ID
        """
    )


def list_building_profiles() -> list[BuildingProfile]:
    """All 141 building profiles, without the large systems/ticket detail lists."""

    shares = _enrollment_shares()
    buildbps = _buildbps_ratings()
    emergency = _emergency_counts()
    return [
        _profile_from_row(row, shares, buildbps, emergency, include_details=False)
        for row in _building_rows()
    ]


def list_planning_profiles() -> list[BuildingProfile]:
    """Full profiles for the 111 occupied buildings used in capital planning."""

    shares = _enrollment_shares()
    buildbps = _buildbps_ratings()
    emergency = _emergency_counts()
    return [
        _profile_from_row(row, shares, buildbps, emergency, include_details=True)
        for row in _building_rows()
        if row["BUILDING_STATUS_SIM"] == PLANNING_STATUS
    ]


def get_building_profile(building_id: str) -> BuildingProfile | None:
    row = query_one(
        """
        SELECT b.BUILDING_ID, b.SCHOOL_NAME_BUILDBPS, b.NEIGHBORHOOD, b.YEAR_BUILT,
               b.TOTAL_GSF, b.ENROLLMENT_SY2026, b.LOW_INCOME_PCT_SY2026,
               b.DESE_SCHOOL_CODE, b.LAT, b.LON, a.DESIGN_CAPACITY_SIM, a.BUILDING_STATUS_SIM,
               a.YEAR_BUILT_IS_SIMULATED
        FROM derived_school_buildings b
        LEFT JOIN simulated_building_attributes a USING (BUILDING_ID)
        WHERE b.BUILDING_ID = ?
        """,
        (building_id,),
    )
    if row is None:
        return None
    return _profile_from_row(
        row,
        _enrollment_shares(),
        _buildbps_ratings(),
        _emergency_counts(),
        include_details=True,
    )
