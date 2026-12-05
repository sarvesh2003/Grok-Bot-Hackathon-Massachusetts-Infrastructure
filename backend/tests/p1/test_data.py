from pathlib import Path

import pytest

from app.data import data_dir, get_building_profile, list_building_profiles, list_public_concerns, planning_building_ids

pytestmark = pytest.mark.skipif(
    not (Path(data_dir()) / "schools.sqlite").exists(),
    reason="organizers' Grokathon schools.sqlite is not present",
)


def test_planning_cohort_is_occupied_schools_only() -> None:
    ids = planning_building_ids()
    assert len(ids) == 111
    assert len(set(ids)) == 111
    assert "BPS-124" in ids


def test_building_list_is_compact_and_detail_is_full() -> None:
    buildings = list_building_profiles()
    assert len(buildings) == 141
    assert all(not item.systems for item in buildings)
    assert all(not item.ticket_signals for item in buildings)

    detail = get_building_profile("BPS-123")
    assert detail is not None
    assert len(detail.systems) == 18
    assert len(detail.ticket_signals) > 0


def test_quincy_profile_and_labels_come_from_source_data() -> None:
    profile = get_building_profile("BPS-123")
    assert profile is not None
    assert profile.name == "Quincy, Josiah Elementary"
    assert profile.enrollment_sy2026 == 719
    assert profile.design_capacity == 1290
    assert profile.utilization == 0.557
    assert profile.shares_enrollment_with == ["BPS-126"]
    assert profile.buildbps_2015["boilers"] == "Adequate"
    assert profile.labels["enrollment_sy2026"].value == "PUBLIC"
    assert profile.labels["systems"].value == "SIMULATED"
    assert profile.labels["utilization"].value == "DERIVED"

    systems = {system.system: system for system in profile.systems}
    assert systems["Boiler / heating plant"].condition == 2
    assert systems["Controls / building automation"].condition == 5


def test_quincy_public_concern_is_extracted_from_repeated_minutes() -> None:
    concerns = list_public_concerns()
    quincy = [concern for concern in concerns if concern.building_id == "BPS-123"]
    assert len(quincy) == 1
    concern = quincy[0]
    assert concern.times_raised == 5
    assert concern.meeting_dates == ["2025-01-15", "2025-11-19", "2026-01-21", "2026-02-11", "2026-11-18"]
    assert "boiler must be broken again" in concern.text
    assert len(concern.source_ids) == 5


def test_planning_profiles_are_full_and_cost_options_preserve_missing_values() -> None:
    from app.data import get_cost_options, list_planning_profiles

    profiles = list_planning_profiles()
    assert len(profiles) == 111
    assert all(profile.status == "Occupied - school" for profile in profiles)
    assert all(len(profile.systems) == 18 for profile in profiles)
    assert all(len(profile.ticket_signals) > 0 for profile in profiles)

    rows = get_cost_options("BPS-124")
    assert len(rows) == 4
    assert {row["option"] for row in rows} == {
        "Repair: Poor/Critical systems only",
        "Renovate in place",
        "Addition / renovation",
        "Replace (new building)",
    }
    assert all(isinstance(row["cost_low_usd"], float) for row in rows)
    assert all(isinstance(row["cost_high_usd"], float) for row in rows)


def test_system_groups_are_available_for_optimizer_weighting() -> None:
    from app.data import system_groups

    groups = system_groups()
    assert len(groups) == 18
    assert groups["Boiler / heating plant"] == "HVAC"
    assert groups["Controls / building automation"] == "HVAC"


def test_techboston_evidence_is_assembled_from_real_sources() -> None:
    from app.data import get_evidence_records

    records = get_evidence_records("BPS-124", "Boiler / heating plant")
    by_type = {record.source_type.value: record for record in records}
    assert by_type["system_table"].value == "2"
    assert "installed 2011" in (by_type["system_table"].excerpt or "")
    assert by_type["work_order"].value == "171"
    assert "171 work orders" in (by_type["work_order"].excerpt or "")
    assert by_type["buildbps_2015"].value == "Moderate"
    minutes = [record for record in records if record.source_type.value == "minutes_pdf"]
    assert minutes
    assert any("third winter" in (record.excerpt or "") for record in minutes)


def test_year_built_label_follows_the_simulated_flag() -> None:
    from app.data.db import query

    flagged = {row["BUILDING_ID"] for row in query("SELECT BUILDING_ID FROM simulated_building_attributes WHERE YEAR_BUILT_IS_SIMULATED = 'True'")}
    assert flagged
    for profile in list_building_profiles():
        expected = "SIMULATED" if profile.building_id in flagged else "PUBLIC"
        assert profile.labels["year_built"].value == expected, profile.building_id


def test_missing_enrollment_and_capacity_stay_none_not_zero() -> None:
    from app.data.db import query

    raw = {
        row["BUILDING_ID"]: (row["ENROLLMENT_SY2026"], row["DESIGN_CAPACITY_SIM"])
        for row in query(
            "SELECT b.BUILDING_ID, b.ENROLLMENT_SY2026, a.DESIGN_CAPACITY_SIM FROM derived_school_buildings b "
            "LEFT JOIN simulated_building_attributes a USING (BUILDING_ID)"
        )
    }
    for profile in list_building_profiles():
        enrollment, capacity = raw[profile.building_id]
        if enrollment in (None, ""):
            assert profile.enrollment_sy2026 is None and profile.utilization is None
        if capacity in (None, ""):
            assert profile.design_capacity is None and profile.utilization is None


def test_shorter_building_name_inside_a_longer_one_is_not_a_mention() -> None:
    from app.data.minutes import _mentions

    names = ["community academy", "community academy of science & health*"]
    assert not _mentions("parents at community academy of science & health* asked", "community academy", names)
    assert _mentions("by contrast, community academy is under half full", "community academy", names)
