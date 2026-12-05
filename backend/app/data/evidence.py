"""Raw evidence records assembled from source data.

This module exposes citations; it does not decide whether evidence conflicts and
never creates or approves an override.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3

from app.contracts import EvidenceRecord, Label, SourceType
from app.data.db import clean_text, parse_float, parse_int, query, query_one
from app.data.minutes import find_minutes_mentions

BUILDBPS_SYSTEM_COLUMNS = {
    "Accessibility (entrances, toilets, routes)": "SMMA_FA_Accessibility",
    "Electrical service & distribution": "SMMA_FA_Electrical_Service",
    "Lighting": "SMMA_FA_Lighting_Quantity_Control",
    "Exterior walls & masonry": "SMMA_FA_Facade",
    "Roof": "SMMA_FA_Roof_Membrane",
    "Windows & exterior doors": "SMMA_FA_Windows",
    "Boiler / heating plant": "SMMA_FA_Boilers",
    "Heating distribution (piping, radiators)": "SMMA_FA_Heating_Distribution_Systems",
    "Ventilation / air handling": "SMMA_FA_Ventilation_Distribution_Systems",
    "Fire alarm & life safety": "SMMA_FA_Life_Safety",
    "Fire sprinklers": "SMMA_FA_FP_Sprinklers",
    "Plumbing distribution": "SMMA_FA_Plumbing_Distribution_Systems",
    "Toilets & plumbing fixtures": "SMMA_FA_Toilets_Fixtures",
    "Secure entry": "SMMA_FA_Security_Entry",
}

WORK_ORDER_TERMS = {
    "Accessibility (entrances, toilets, routes)": ["accessible", "accessibility", "wheelchair", "entrance"],
    "Elevator / vertical access": ["elevator", "lift"],
    "Electrical service & distribution": ["electrical", "power outage", "breaker", "outlet"],
    "Lighting": ["light", "lighting", "lamp"],
    "Exterior walls & masonry": ["masonry", "wall", "facade", "brick"],
    "Roof": ["roof", "leak", "ceiling tile"],
    "Windows & exterior doors": ["window", "door"],
    "Boiler / heating plant": ["boiler", "no heat", "flame failure", "lockout"],
    "Controls / building automation": ["controls", "thermostat", "building automation", "temperature sensor"],
    "Cooling": ["cooling", "chiller", "air conditioning", "a/c", "ac "],
    "Heating distribution (piping, radiators)": ["radiator", "steam trap", "uneven heat", "heating distribution", "cold in room"],
    "Ventilation / air handling": ["ventilation", "air handling", "unit ventilator", "exhaust", "air quality"],
    "Fire alarm & life safety": ["fire alarm", "life safety", "egress", "exit light"],
    "Fire sprinklers": ["sprinkler"],
    "Plumbing distribution": ["plumbing", "pipe", "water leak", "sewer"],
    "Toilets & plumbing fixtures": ["toilet", "fixture", "faucet", "sink", "water bottle filler"],
    "Secure entry": ["secure entry", "door lock", "intercom", "security"],
    "Site paving, play areas & drainage": ["paving", "play area", "drainage", "sidewalk", "parking"],
}

# SQL LIKE patterns for failure/performance signals whose plain system tokens are
# too broad (for example, "boiler room" is a location, not necessarily a boiler failure).
WORK_ORDER_SQL_PATTERNS = {
    "Boiler / heating plant": ["%oiler%down%", "No heat building-wide%", "%flame failure%", "%lockout%"],
    # Roof leaks in this dataset are skylight leaks; unqualified "leaking" tickets are
    # radiators or sinks and belong to those systems, not the roof.
    "Roof": ["%roof%", "%ceiling tile%", "%leak at skylight%"],
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")[:56]


def _money(value: object) -> str:
    number = parse_float(value)
    return "missing" if number is None else f"${number:,.0f}"


def _assessment_year(assessed_by: object) -> str | None:
    text = clean_text(assessed_by)
    if not text:
        return None
    match = re.search(r"(20\d{2})", text)
    return match.group(1) if match else None


def _system_rows(building_id: str, system: str | None) -> list[sqlite3.Row]:
    sql = """
        SELECT SYSTEM, SYSTEM_GROUP, CONDITION_1_TO_5, CONDITION_LABEL,
               INSTALL_OR_LAST_REPLACED, EXPECTED_LIFE_YRS, DEFICIENCY,
               REPAIR_COST_USD, REPLACEMENT_COST_USD, URGENCY, ASSESSED_BY
        FROM simulated_building_systems
        WHERE BUILDING_ID = ?
    """
    params: tuple[object, ...] = (building_id,)
    if system is not None:
        sql += " AND SYSTEM = ?"
        params = (building_id, system)
    sql += " ORDER BY SYSTEM_GROUP, SYSTEM"
    return query(sql, params)


def _system_table_evidence(building_id: str, row: sqlite3.Row) -> EvidenceRecord:
    system = str(row["SYSTEM"])
    condition = clean_text(row["CONDITION_1_TO_5"])
    condition_label = clean_text(row["CONDITION_LABEL"])
    installed = parse_int(row["INSTALL_OR_LAST_REPLACED"])
    assessed_by = clean_text(row["ASSESSED_BY"])
    pieces = [f"Rated {condition}" + (f" ({condition_label})" if condition_label else "")]
    if installed is not None:
        pieces.append(f"installed {installed}")
    if assessed_by:
        pieces.append(assessed_by)
    pieces.append(f"repair {_money(row['REPAIR_COST_USD'])}")
    pieces.append(f"replacement {_money(row['REPLACEMENT_COST_USD'])}")
    return EvidenceRecord(
        id=f"ev-{_slug(building_id)}-{_slug(system)}-system-table",
        building_id=building_id,
        system=system,
        source_type=SourceType.SYSTEM_TABLE,
        source_id="simulated_building_systems",
        page_or_key=f"{building_id}/{system}",
        field="CONDITION_1_TO_5",
        value=condition,
        observed_date=_assessment_year(assessed_by),
        excerpt="; ".join(pieces),
        label=Label.SIMULATED,
    )


def _work_order_evidence(building_id: str, system: str) -> EvidenceRecord | None:
    terms = WORK_ORDER_TERMS.get(system, [])
    if not terms:
        return None
    patterns = WORK_ORDER_SQL_PATTERNS.get(system, [f"%{term}%" for term in terms])
    clauses = " OR ".join(["DESCRIPTION LIKE ?"] * len(patterns))
    params: tuple[object, ...] = (building_id, *patterns)
    rows = query(
        f"""
        SELECT DESCRIPTION, TRADE, COUNT(*) AS n,
               SUM(PRIORITY = 'Emergency') AS emergency_n,
               MIN(DATE_OPENED) AS first_opened, MAX(DATE_OPENED) AS last_opened,
               GROUP_CONCAT(WORK_ORDER_ID) AS ids
        FROM simulated_work_orders
        WHERE BUILDING_ID = ? AND ({clauses})
        GROUP BY DESCRIPTION, TRADE
        ORDER BY n DESC, DESCRIPTION
        """,
        params,
    )
    if not rows:
        return None
    total = sum(int(row["n"]) for row in rows)
    emergency = sum(int(row["emergency_n"] or 0) for row in rows)
    ids = [item for row in rows for item in (clean_text(row["ids"]) or "").split(",") if item][:5]
    patterns = "; ".join(f"{row['DESCRIPTION']} ({int(row['n'])})" for row in rows[:3])
    first = min(clean_text(row["first_opened"]) or "9999" for row in rows)
    last = max(clean_text(row["last_opened"]) or "" for row in rows)
    return EvidenceRecord(
        id=f"ev-{_slug(building_id)}-{_slug(system)}-work-orders",
        building_id=building_id,
        system=system,
        source_type=SourceType.WORK_ORDER,
        source_id="simulated_work_orders",
        page_or_key=",".join(ids),
        field="count",
        value=str(total),
        observed_date=f"{first} to {last}" if first != "9999" and last else None,
        excerpt=f"{total} work orders matching {system} terms ({emergency} emergency); top patterns: {patterns}",
        label=Label.SIMULATED,
    )


def _buildbps_evidence(building_id: str, system: str) -> EvidenceRecord | None:
    column = BUILDBPS_SYSTEM_COLUMNS.get(system)
    if not column:
        return None
    key = building_id.removeprefix("BPS-")
    row = query_one(f'SELECT SMMA_Identifier, {column} FROM "public_schools_buildbps_2015-16" WHERE SMMA_Identifier = ?', (key,))
    if row is None and key.isdigit():
        row = query_one(f'SELECT SMMA_Identifier, {column} FROM "public_schools_buildbps_2015-16" WHERE SMMA_Identifier = ?', (str(int(key)),))
    if row is None:
        return None
    value = clean_text(row[column])
    if value is None:
        return None
    return EvidenceRecord(
        id=f"ev-{_slug(building_id)}-{_slug(system)}-buildbps-2015",
        building_id=building_id,
        system=system,
        source_type=SourceType.BUILDBPS_2015,
        source_id="public_schools_buildbps_2015-16",
        page_or_key=f"SMMA_Identifier={row['SMMA_Identifier']}",
        field=column,
        value=value,
        observed_date="2015",
        excerpt=f"BuildBPS 2015 {system}: {value}",
        label=Label.PUBLIC,
    )


def _minutes_evidence(building_id: str, system: str) -> list[EvidenceRecord]:
    building = query_one("SELECT SCHOOL_NAME_BUILDBPS FROM derived_school_buildings WHERE BUILDING_ID = ?", (building_id,))
    if building is None:
        return []
    terms = WORK_ORDER_TERMS.get(system) or [part for part in re.split(r"[^A-Za-z]+", system) if len(part) > 3]
    records = []
    for mention in find_minutes_mentions(str(building["SCHOOL_NAME_BUILDBPS"]), terms):
        records.append(
            EvidenceRecord(
                id=(
                    f"ev-{_slug(building_id)}-{_slug(system)}-minutes-{mention.meeting_date}-p{mention.page}-"
                    f"{hashlib.sha1(mention.text.encode('utf-8')).hexdigest()[:8]}"
                ),
                building_id=building_id,
                system=system,
                source_type=SourceType.MINUTES_PDF,
                source_id=mention.source_id,
                page_or_key=f"p{mention.page}",
                field="mention",
                value=None,
                observed_date=mention.meeting_date,
                excerpt=mention.text,
                label=Label.SIMULATED,
            )
        )
    return records


def get_evidence_records(building_id: str, system: str | None = None) -> list[EvidenceRecord]:
    """Return cited source records for one building, optionally one system."""

    records: list[EvidenceRecord] = []
    for row in _system_rows(building_id, system):
        system_name = str(row["SYSTEM"])
        records.append(_system_table_evidence(building_id, row))
        work_orders = _work_order_evidence(building_id, system_name)
        if work_orders is not None:
            records.append(work_orders)
        buildbps = _buildbps_evidence(building_id, system_name)
        if buildbps is not None:
            records.append(buildbps)
        records.extend(_minutes_evidence(building_id, system_name))
    return records
