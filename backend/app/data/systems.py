"""System taxonomy helpers."""

from app.data.db import query


def system_groups() -> dict[str, str]:
    """Map each system name to its system group exactly as published."""

    rows = query(
        """
        SELECT SYSTEM, SYSTEM_GROUP
        FROM simulated_building_systems
        GROUP BY SYSTEM, SYSTEM_GROUP
        ORDER BY SYSTEM
        """
    )
    return {str(row["SYSTEM"]): str(row["SYSTEM_GROUP"]) for row in rows}
