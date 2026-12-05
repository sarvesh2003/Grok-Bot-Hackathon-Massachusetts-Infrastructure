"""Cost-option rows from the organizers' simulated cost table."""

from __future__ import annotations

from typing import TypedDict

from app.data.db import clean_text, parse_float, parse_int, query


class CostOptionRow(TypedDict):
    building_id: str
    option: str
    cost_low_usd: float | None
    cost_high_usd: float | None
    duration_years_low: int | None
    duration_years_high: int | None
    msba_path: str | None
    cost_basis: str | None
    source: str | None


def get_cost_options(building_id: str | None = None) -> list[CostOptionRow]:
    """Return raw cost-option rows with missing numeric values preserved as None."""

    sql = """
        SELECT BUILDING_ID, OPTION, COST_LOW_USD, COST_HIGH_USD,
               DURATION_YEARS_LOW, DURATION_YEARS_HIGH, MSBA_PATH, COST_BASIS, SOURCE
        FROM simulated_cost_options
    """
    params: tuple[object, ...] = ()
    if building_id is not None:
        sql += " WHERE BUILDING_ID = ?"
        params = (building_id,)
    sql += " ORDER BY BUILDING_ID, OPTION"
    return [
        {
            "building_id": str(row["BUILDING_ID"]),
            "option": str(row["OPTION"]),
            "cost_low_usd": parse_float(row["COST_LOW_USD"]),
            "cost_high_usd": parse_float(row["COST_HIGH_USD"]),
            "duration_years_low": parse_int(row["DURATION_YEARS_LOW"]),
            "duration_years_high": parse_int(row["DURATION_YEARS_HIGH"]),
            "msba_path": clean_text(row["MSBA_PATH"]),
            "cost_basis": clean_text(row["COST_BASIS"]),
            "source": clean_text(row["SOURCE"]),
        }
        for row in query(sql, params)
    ]
