from collections import Counter
from pathlib import Path

import pytest

from app.data import data_dir, list_building_profiles
from app.evidence.quality import data_quality_flags

pytestmark = pytest.mark.skipif(
    not (Path(data_dir()) / "schools.sqlite").exists(),
    reason="organizers' Grokathon schools.sqlite is not present",
)


def test_verified_missing_counts_and_planning_status() -> None:
    profiles = list_building_profiles()
    missing_enrollment = [profile for profile in profiles if profile.enrollment_sy2026 is None]
    assert len(missing_enrollment) == 30
    assert all(profile.status != "Occupied - school" for profile in missing_enrollment)
    assert sum(profile.low_income_pct is None for profile in profiles) == 30
    assert all(profile.design_capacity is not None for profile in profiles)
    assert all(profile.buildbps_2015 != {} for profile in profiles)


def test_data_quality_flag_counts_and_unique_ids() -> None:
    flags = data_quality_flags()
    assert len(flags) == 569
    assert Counter(flag.kind for flag in flags) == {"missing": 291, "stale": 252, "join": 26}
    assert len({flag.id for flag in flags}) == len(flags)
    assert all(flag.label.value == "DERIVED" for flag in flags)

    missing_fields = Counter(flag.field for flag in flags if flag.kind == "missing")
    assert missing_fields == {
        "INSTALL_OR_LAST_REPLACED": 224,
        "ENROLLMENT_SY2026": 30,
        "LOW_INCOME_PCT_SY2026": 30,
        "YEAR_BUILT": 5,
        "TOTAL_GSF": 2,
    }
    assert "DESIGN_CAPACITY_SIM" not in missing_fields
    assert "CONDITION_1_TO_5" not in missing_fields
    assert "REPAIR_COST_USD" not in missing_fields
    assert "REPLACEMENT_COST_USD" not in missing_fields
    assert "public_schools_buildbps_2015-16" not in missing_fields

    system_stale = [flag for flag in flags if flag.kind == "stale" and flag.building_id is not None]
    assert len(system_stale) == 251
    assert len({flag.building_id for flag in system_stale}) == 103
    bla = next(flag for flag in system_stale if flag.building_id == "BPS-049" and flag.system == "Accessibility (entrances, toilets, routes)")
    assert "Installed 1982" in bla.detail
    assert "expected life 30 years" in bla.detail
    assert "end of life in 2012" in bla.detail
    assert "rated 2 (Good)" in bla.detail
    assert bla.detail.endswith("the rating or the install year may be outdated; confirm")


def test_no_stale_system_flag_when_installed_year_is_missing() -> None:
    flags = data_quality_flags()
    missing_install = {
        (flag.building_id, flag.system)
        for flag in flags
        if flag.kind == "missing" and flag.field == "INSTALL_OR_LAST_REPLACED" and flag.system is not None
    }
    assert missing_install
    assert not {
        (flag.building_id, flag.system)
        for flag in flags
        if flag.kind == "stale" and flag.system is not None
    } & missing_install


def test_district_and_join_flags() -> None:
    flags = data_quality_flags()
    buildbps = [
        flag
        for flag in flags
        if flag.building_id is None and flag.kind == "stale" and flag.field == "public_schools_buildbps_2015-16"
    ]
    assert len(buildbps) == 1
    assert "context only, never a current condition" in buildbps[0].detail

    enrollment_joins = [flag for flag in flags if flag.kind == "join" and flag.field == "ENROLLMENT_SY2026"]
    assert len(enrollment_joins) == 23
    profiles = list_building_profiles()
    shared_groups = {
        frozenset([profile.building_id, *profile.shares_enrollment_with])
        for profile in profiles
        if profile.shares_enrollment_with
    }
    assert len(shared_groups) == 11
    quincy = next(flag for flag in enrollment_joins if flag.building_id == "BPS-123")
    assert "BPS-126" in quincy.detail and "719" in quincy.detail and "count those students once" in quincy.detail

    commitment_joins = [flag for flag in flags if flag.kind == "join" and flag.field == "public_capital_plan_fy27"]
    assert len(commitment_joins) == 3
    assert sorted((flag.building_id or "") for flag in commitment_joins) == ["", "BPS-068", "BPS-069"]
    ruth = [flag for flag in commitment_joins if flag.building_id in ("BPS-068", "BPS-069")]
    assert len(ruth) == 2
    assert all("Ruth Batson Academy" in flag.detail and "not attributed to either" in flag.detail for flag in ruth)
    stadium = next(flag for flag in commitment_joins if flag.building_id is None)
    assert "White Stadium" in stadium.detail and "492.0 m" in stadium.detail


def test_data_quality_is_deterministic() -> None:
    first = [flag.model_dump(mode="json") for flag in data_quality_flags()]
    second = [flag.model_dump(mode="json") for flag in data_quality_flags()]
    assert first == second
