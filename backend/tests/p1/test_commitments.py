from collections import Counter
from pathlib import Path

import pytest

from app.contracts import Label
from app.data import building_commitment_summary, data_dir, list_building_profiles, list_commitments

pytestmark = pytest.mark.skipif(
    not (Path(data_dir()) / "schools.sqlite").exists(),
    reason="organizers' Grokathon schools.sqlite is not present",
)


def _by_location(location: str):
    return next(row for row in list_commitments() if row["location"] == location)


def test_fy27_rows_are_unique_labeled_and_ordered() -> None:
    rows = list_commitments()
    assert len(rows) == 51
    assert len({row["id"] for row in rows}) == 51
    assert [row["id"] for row in rows] == sorted(row["id"] for row in rows)
    assert all(row["fiscal_year"] == "FY27" for row in rows)
    assert all(row["source_id"] == "public_capital_plan_fy27" for row in rows)
    assert all(row["page_or_key"].startswith("OBJECTID_1=") for row in rows)
    assert all(row["label"] is Label.PUBLIC for row in rows)
    assert all(row["match_label"] is Label.DERIVED for row in rows)
    assert all(isinstance(row["total_budget_usd"], float) for row in rows)
    assert Counter(row["match_method"] for row in rows) == {
        "coordinates": 30,
        "district_wide": 16,
        "coordinates+name": 3,
        "unmatched": 1,
        "ambiguous": 1,
    }


def test_blank_location_rows_are_district_wide_and_not_in_building_lists() -> None:
    rows = list_commitments()
    blank = [row for row in rows if row["location"] is None]
    assert len(blank) == 16
    assert all(row["match_method"] == "district_wide" for row in blank)
    assert all(row["building_ids"] == [] and row["candidate_building_ids"] == [] for row in blank)
    blank_ids = {row["id"] for row in blank}
    for building in list_building_profiles():
        assert blank_ids.isdisjoint(row["id"] for row in list_commitments(building.building_id))


def test_program_budget_is_one_repeated_program_total_not_a_per_building_cost() -> None:
    rows = [row for row in list_commitments() if row["project_number"] == "CPS25233"]
    assert len(rows) == 6
    assert all(row["program_row_count"] == 6 for row in rows)
    assert all(row["budget_is_program_total"] for row in rows)
    assert all(row["total_budget_usd"] == 1_200_000.0 for row in rows)

    blackstone = "BPS-079"
    summary = building_commitment_summary(blackstone)
    attributed = list_commitments(blackstone)
    manual = sum(
        float(row["total_budget_usd"])
        for row in attributed
        if row["building_ids"] == [blackstone] and not row["budget_is_program_total"]
    )
    assert summary["program_rows"] >= 1
    assert summary["single_building_budget_usd"] == manual == 500_000.0
    assert summary["single_building_budget_usd"] != 1_200_000.0
    assert summary["labels"] == {"single_building_budget_usd": Label.DERIVED}


def test_coordinate_name_tie_breaks() -> None:
    brighton = _by_location("Brighton High")
    assert brighton["match_method"] == "coordinates+name"
    assert brighton["building_ids"] == ["BPS-060"]
    assert brighton["candidate_building_ids"] == ["BPS-060", "BPS-045A", "BPS-045B"]
    assert brighton["match_distance_m"] == 83.5

    muniz = _by_location("Margarita Muñiz Academy")
    assert muniz["match_method"] == "coordinates+name"
    assert muniz["building_ids"] == ["BPS-040B"]
    assert muniz["candidate_building_ids"] == ["BPS-040A", "BPS-040B"]
    assert muniz["match_distance_m"] == 21.7

    west_roxbury = _by_location("West Roxbury Education Complex")
    assert west_roxbury["match_method"] == "coordinates+name"
    assert west_roxbury["building_ids"] == ["BPS-011B"]
    assert west_roxbury["candidate_building_ids"] == ["BPS-011A", "BPS-011B"]
    assert west_roxbury["match_distance_m"] == 24.1

    ruth_batson = _by_location("Ruth Batson Academy")
    assert ruth_batson["match_method"] == "ambiguous"
    assert ruth_batson["building_ids"] == []
    assert ruth_batson["candidate_building_ids"] == ["BPS-068", "BPS-069"]
    assert ruth_batson["match_distance_m"] == 40.7


def test_white_stadium_is_unmatched_with_nearest_distance() -> None:
    stadium = _by_location("White Stadium")
    assert stadium["match_method"] == "unmatched"
    assert stadium["building_ids"] == []
    assert stadium["candidate_building_ids"] == []
    assert stadium["match_distance_m"] == 492.0


def test_building_with_no_commitments_has_zero_float_summary() -> None:
    summary = building_commitment_summary("BPS-002")
    assert list_commitments("BPS-002") == []
    assert summary["single_building_projects"] == 0
    assert summary["single_building_budget_usd"] == 0.0
    assert isinstance(summary["single_building_budget_usd"], float)
    assert summary["program_rows"] == 0
    assert summary["ambiguous_rows"] == 0


def test_missing_budget_makes_the_building_sum_unknown_not_zero(monkeypatch) -> None:
    from app.data import commitments

    rows = commitments.list_commitments()
    target = next(row for row in rows if len(row["building_ids"]) == 1 and not row["budget_is_program_total"])
    patched = tuple({**row, "total_budget_usd": None} if row["id"] == target["id"] else row for row in rows)
    monkeypatch.setattr(commitments, "_commitments", lambda: patched)
    summary = commitments.building_commitment_summary(target["building_ids"][0])
    assert summary["single_building_projects"] >= 1
    assert summary["single_building_budget_usd"] is None
