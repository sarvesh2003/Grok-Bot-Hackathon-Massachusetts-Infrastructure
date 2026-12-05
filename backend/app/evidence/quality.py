"""Missing, stale and join data-quality flags.

AS_OF_YEAR is a stated planning assumption for the 2026 capital-planning cycle,
not a value read from the data. Missing values are surfaced as missing and never
filled with zero.
"""

from __future__ import annotations

import re
from functools import lru_cache

from app.contracts import PLANNING_STATUS, BuildingProfile, DataQualityFlag, Label, SystemCondition
from app.data import get_building_profile, list_building_profiles, list_commitments

AS_OF_YEAR = 2026

_BUILDING_FIELDS = (
    ("enrollment_sy2026", "ENROLLMENT_SY2026", "derived_school_buildings"),
    ("low_income_pct", "LOW_INCOME_PCT_SY2026", "derived_school_buildings"),
    ("design_capacity", "DESIGN_CAPACITY_SIM", "simulated_building_attributes"),
    ("year_built", "YEAR_BUILT", "derived_school_buildings"),
    ("total_gsf", "TOTAL_GSF", "derived_school_buildings"),
    ("status", "BUILDING_STATUS_SIM", "simulated_building_attributes"),
)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


@lru_cache(maxsize=None)
def _cached_profile(building_id: str) -> BuildingProfile | None:
    return get_building_profile(building_id)


def _flag(
    *,
    building_id: str | None,
    system: str | None,
    kind: str,
    field: str,
    detail: str,
    source_ids: list[str],
    commitment_id: str | None = None,
) -> DataQualityFlag:
    base = f"dq-{kind}-{_slug(building_id or 'district')}-{_slug(system or field)}"
    if commitment_id is not None:
        base += f"-{commitment_id}"
    return DataQualityFlag(
        id=base,
        building_id=building_id,
        system=system,
        kind=kind,
        field=field,
        detail=detail,
        source_ids=source_ids,
        label=Label.DERIVED,
    )


def _status_clause(status: str | None) -> str:
    if status is None:
        return "Building status is also missing."
    quoted = f"Building status is '{status}'."
    if status != PLANNING_STATUS:
        return quoted + " It is not used in capital planning because only 'Occupied - school' buildings are planned."
    return quoted + " It is in the occupied-school planning cohort."


def _missing_building_flags(profile: BuildingProfile) -> list[DataQualityFlag]:
    flags: list[DataQualityFlag] = []
    for attribute, field, source_id in _BUILDING_FIELDS:
        if getattr(profile, attribute) is None:
            flags.append(
                _flag(
                    building_id=profile.building_id,
                    system=None,
                    kind="missing",
                    field=field,
                    detail=(
                        f"{field} is missing for '{profile.name}'; it is shown as n/a, never 0. "
                        + _status_clause(profile.status)
                    ),
                    source_ids=[source_id],
                )
            )
    if profile.buildbps_2015 == {}:
        field = "public_schools_buildbps_2015-16"
        flags.append(
            _flag(
                building_id=profile.building_id,
                system=None,
                kind="missing",
                field=field,
                detail=(
                    f"No BuildBPS 2015-16 row joins to '{profile.name}'; it is shown as n/a, never 0. "
                    + _status_clause(profile.status)
                ),
                source_ids=[field],
            )
        )
    return flags


def _missing_system_flags(building_id: str, system: SystemCondition) -> list[DataQualityFlag]:
    checks = (
        (system.installed is None, "INSTALL_OR_LAST_REPLACED", "shown as n/a, never 0"),
        (system.condition is None, "CONDITION_1_TO_5", "shown as n/a, never 0"),
        (system.repair_cost_usd is None, "REPAIR_COST_USD", "the option is provisional until staff supply it"),
        (system.replacement_cost_usd is None, "REPLACEMENT_COST_USD", "the option is provisional until staff supply it"),
    )
    return [
        _flag(
            building_id=building_id,
            system=system.system,
            kind="missing",
            field=field,
            detail=f"{system.system}: {field} is missing; {consequence}.",
            source_ids=["simulated_building_systems"],
        )
        for missing, field, consequence in checks
        if missing
    ]


def _stale_system_flag(building_id: str, system: SystemCondition) -> DataQualityFlag | None:
    if (
        system.installed is None
        or system.expected_life_yrs is None
        or system.condition is None
        or system.condition > 2
        or system.installed + system.expected_life_yrs >= AS_OF_YEAR
    ):
        return None
    end_of_life = system.installed + system.expected_life_yrs
    label = f" ({system.condition_label})" if system.condition_label else ""
    assessed_by = system.assessed_by or "unknown assessor"
    return _flag(
        building_id=building_id,
        system=system.system,
        kind="stale",
        field="INSTALL_OR_LAST_REPLACED",
        detail=(
            f"Installed {system.installed} with expected life {system.expected_life_yrs} years reaches "
            f"end of life in {end_of_life}, yet it is rated {system.condition}{label} by '{assessed_by}': "
            "the rating or the install year may be outdated; confirm"
        ),
        source_ids=["simulated_building_systems"],
    )


def _district_buildbps_flag() -> DataQualityFlag:
    field = "public_schools_buildbps_2015-16"
    return _flag(
        building_id=None,
        system=None,
        kind="stale",
        field=field,
        detail=(
            "BuildBPS ratings are from 2015-16, about 10 years older than the 2024-25 consultant "
            "assessments; context only, never a current condition."
        ),
        source_ids=[field],
    )


def _join_enrollment_flag(profile: BuildingProfile) -> DataQualityFlag:
    enrollment = "missing" if profile.enrollment_sy2026 is None else str(profile.enrollment_sy2026)
    others = ", ".join(profile.shares_enrollment_with)
    return _flag(
        building_id=profile.building_id,
        system=None,
        kind="join",
        field="ENROLLMENT_SY2026",
        detail=(
            f"Shares its DESE school code and its SY2026 enrollment of {enrollment} students with "
            f"{others}; count those students once."
        ),
        source_ids=["derived_school_buildings"],
    )


def _money(value: float | None) -> str:
    return "missing" if value is None else f"${value:,.0f}"


def _commitment_flags(building_id: str | None) -> list[DataQualityFlag]:
    flags: list[DataQualityFlag] = []
    field = "public_capital_plan_fy27"
    for row in list_commitments():
        if row["match_method"] == "ambiguous":
            candidates = row["candidate_building_ids"]
            for candidate in candidates:
                if building_id is not None and candidate != building_id:
                    continue
                distance = "unknown" if row["match_distance_m"] is None else f"{row['match_distance_m']:.1f}"
                flags.append(
                    _flag(
                        building_id=candidate,
                        system=None,
                        kind="join",
                        field=field,
                        detail=(
                            f"'{row['project_title']}' has a published budget of {_money(row['total_budget_usd'])} "
                            f"and is {distance} m from the nearest building; candidates are {', '.join(candidates)}, "
                            "but it is not attributed to either."
                        ),
                        source_ids=[field],
                        commitment_id=row["id"],
                    )
                )
        elif row["match_method"] == "unmatched" and row["location"] and building_id is None:
            distance = "unknown" if row["match_distance_m"] is None else f"{row['match_distance_m']:.1f}"
            flags.append(
                _flag(
                    building_id=None,
                    system=None,
                    kind="join",
                    field=field,
                    detail=(
                        f"'{row['location']}' in '{row['project_title']}' has coordinates but no building within "
                        f"150 m; the nearest building is {distance} m away. It remains unmatched."
                    ),
                    source_ids=[field],
                    commitment_id=row["id"],
                )
            )
    return flags


def data_quality_flags(building_id: str | None = None) -> list[DataQualityFlag]:
    """Surface missing, stale and unjoinable values without changing them."""

    profiles = list_building_profiles()
    if building_id is not None:
        profiles = [profile for profile in profiles if profile.building_id == building_id]

    flags: list[DataQualityFlag] = []
    for compact in profiles:
        flags.extend(_missing_building_flags(compact))
        if compact.shares_enrollment_with:
            flags.append(_join_enrollment_flag(compact))
        full = _cached_profile(compact.building_id)
        if full is None:
            continue
        for system in full.systems:
            flags.extend(_missing_system_flags(compact.building_id, system))
            stale = _stale_system_flag(compact.building_id, system)
            if stale is not None:
                flags.append(stale)

    if building_id is None:
        flags.append(_district_buildbps_flag())
    flags.extend(_commitment_flags(building_id))
    return sorted(flags, key=lambda item: (item.building_id or "", item.kind, item.system or "", item.field, item.id))
