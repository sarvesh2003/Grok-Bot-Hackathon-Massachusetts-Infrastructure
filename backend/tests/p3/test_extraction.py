"""Consultant PDF extraction (P3-B). Real-data tests skip when the organizers' data is absent."""

from pathlib import Path

import pytest

from app.contracts import Label, SourceType
from app.data import data_dir
from app.extraction.fca import _repair_header, list_reports, parse_report, report_for_building
from app.extraction.scales import RatingScale, detect_scale, map_rating

HAS_DATA = (Path(data_dir()) / "schools.sqlite").exists() and (
    Path(data_dir()) / "docs" / "SIMULATED_fca_reports"
).exists()
needs_data = pytest.mark.skipif(not HAS_DATA, reason="organizers' Grokathon data is not present")


# --- pure unit tests (no data needed) ---------------------------------------


def test_detect_the_three_scales() -> None:
    assert detect_scale("1-5 scale: 1 Excellent, 2 Good, 3 Fair, 4 Poor, 5 Critical") is RatingScale.NUMERIC_1_5
    assert detect_scale("Good / Fair / Poor / Failed") is RatingScale.GOOD_FAIR_POOR_FAILED
    assert detect_scale("Percent of expected service life remaining") is RatingScale.LIFE_REMAINING_PCT
    assert detect_scale(None) is RatingScale.UNKNOWN
    assert detect_scale("stars out of ten") is RatingScale.UNKNOWN


def test_numeric_and_word_mapping() -> None:
    assert map_rating(RatingScale.NUMERIC_1_5, "4").condition == 4
    assert map_rating(RatingScale.NUMERIC_1_5, "4.0").condition == 4
    assert map_rating(RatingScale.GOOD_FAIR_POOR_FAILED, "Failed").condition == 5
    good = map_rating(RatingScale.GOOD_FAIR_POOR_FAILED, "Good")
    assert good.condition == 2 and good.allowed_conditions() == {1, 2} and not good.exact


def test_missing_is_never_zero() -> None:
    for scale in RatingScale:
        assert map_rating(scale, None).condition is None
        assert map_rating(scale, "").condition is None
    assert map_rating(RatingScale.NUMERIC_1_5, "seven").condition is None
    assert map_rating(RatingScale.LIFE_REMAINING_PCT, "Not present").condition is None


def test_life_remaining_is_indicative_not_comparable() -> None:
    m = map_rating(RatingScale.LIFE_REMAINING_PCT, "0%")
    assert m.condition == 5 and not m.comparable and m.allowed_conditions() == set()
    assert "indicative" in m.rule


def test_header_spill_is_repaired() -> None:
    assert _repair_header(["System", "Installed / replace", "dRating (1-5)", "Observed deficiency"]) == [
        "System", "Installed / replaced", "Rating (1-5)", "Observed deficiency",
    ]
    assert _repair_header(["Service life (yr", "s)Age (yrs)"]) == ["Service life (yrs)", "Age (yrs)"]


# --- real data ----------------------------------------------------------------


@needs_data
def test_all_thirty_reports_parse_with_18_rows() -> None:
    reports = [parse_report(p) for p in list_reports()]
    assert len(reports) == 30
    for r in reports:
        assert r.warnings == [], (r.source_id, r.warnings)
        assert len(r.rows) == 18, r.source_id
        assert r.scale is not RatingScale.UNKNOWN
        assert r.site_visit == r.report_date
    assert {r.consultant: r.scale for r in reports} == {
        "A": RatingScale.NUMERIC_1_5,
        "B": RatingScale.GOOD_FAIR_POOR_FAILED,
        "C": RatingScale.LIFE_REMAINING_PCT,
    }


@needs_data
def test_bla_roof_row_is_read_with_page_citation() -> None:
    report = parse_report(report_for_building("BPS-049"))
    roof = next(r for r in report.rows if r.system == "Roof")
    assert roof.page == 1
    assert roof.installed == 1998
    assert roof.native_rating == "4"
    assert "active leaks" in (roof.deficiency or "")
    assert roof.repair_cost_usd == 375000
    assert "SYNTHETIC" not in (roof.deficiency or "")  # watermark stripped
    # the one row on page 2 keeps its page
    assert next(r for r in report.rows if r.system.startswith("Site paving")).page == 2


@needs_data
def test_bla_roof_conflict_surfaces_from_the_data() -> None:
    from app.extraction.evidence import compare_to_table

    summary = compare_to_table("BPS-049")
    found = {(d.system, d.field): d for d in summary.discrepancies}
    assert set(found) == {("Roof", "condition"), ("Roof", "installed")}
    cond = found[("Roof", "condition")]
    assert (cond.table_value, cond.pdf_value) == ("2", "4")
    inst = found[("Roof", "installed")]
    assert (inst.table_value, inst.pdf_value) == ("2016", "1998")
    assert inst.page == 1 and inst.source_id == "BPS-049_consultant_A_2024-10-17.pdf"
    assert "ev-bps-049-roof-system-table" in cond.evidence_ids
    assert cond.label is Label.DERIVED


@needs_data
def test_consultant_evidence_records_are_cited_and_labeled() -> None:
    from app.extraction.evidence import consultant_evidence

    records = consultant_evidence("BPS-049", "Roof")
    assert {r.field for r in records} >= {"INSTALL_OR_LAST_REPLACED", "DEFICIENCY", "REPAIR_COST_USD"}
    for r in records:
        assert r.source_type is SourceType.CONSULTANT_PDF
        assert r.page_or_key == "p1"
        assert r.label is Label.SIMULATED
        assert r.excerpt
    assert consultant_evidence("BPS-999") == []


@needs_data
def test_scores_by_firm() -> None:
    from app.extraction.scoring import score_extraction

    scores = score_extraction()
    assert set(scores) == {"A", "B", "C"}
    for s in scores.values():
        assert s.row_recall == 1.0
    a = scores["A"]
    assert a.conditions_compared == 180 and a.conditions_agree == 179
    assert [(d["building_id"], d["system"]) for d in a.disagreements] == [("BPS-049", "Roof")] * 2
    assert scores["B"].condition_precision == 1.0
    assert scores["C"].condition_precision is None and not scores["C"].condition_comparable
    assert scores["C"].installed_agreement == 1.0


@needs_data
def test_no_other_building_conflicts_with_its_report() -> None:
    from app.extraction.evidence import buildings_with_reports, compare_to_table

    flagged = {b for b in buildings_with_reports() if compare_to_table(b).discrepancies}
    assert flagged == {"BPS-049"}
