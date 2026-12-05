"""P2-B: ScenarioComparison with scope_changes[] (fixture data, hand-built selections)."""

import json
from pathlib import Path

import pytest

from app.contracts import (
    BuildingProfile,
    OptionKind,
    OverrideProposal,
    PortfolioRequest,
    PortfolioResult,
    ReviewStatus,
    ScenarioComparison,
    Selection,
    SolverStatus,
)
from app.optimizer import calculations
from app.optimizer.compare import compare_portfolios
from app.optimizer.options import CostOptionRow, build_options

FIX = Path(__file__).resolve().parents[3] / "fixtures"
NAMES = {
    "repair": "Repair: Poor/Critical systems only",
    "renovate": "Renovate in place",
    "add_renovate": "Addition / renovation",
    "replace": "Replace (new building)",
}


def load(name):
    return json.loads((FIX / name).read_text())


@pytest.fixture
def profiles():
    return [BuildingProfile(**p) for p in load("building_profiles.json")]


@pytest.fixture
def rows():
    return [
        CostOptionRow("BPS-124", NAMES[o["option"]], o["cost_low"], o["cost_high"])
        for o in load("investment_options_BPS-124_raw.json")
    ]


@pytest.fixture
def override():
    return OverrideProposal(**load("override_accepted_techboston.json"))


def portfolio(pid, snap, options, picks):
    idx = {(o.building_id, o.option): o for o in options}
    sel = [
        Selection(building_id=b, option=k, cost_usd=idx[(b, k)].cost_mid, benefit=float(len(idx[(b, k)].scope_systems)),
                  scope_systems=idx[(b, k)].scope_systems)
        for b, k in picks
    ]
    return PortfolioResult(
        id=pid, request=PortfolioRequest(snapshot_id=snap, weights={}), solver_status=SolverStatus.OPTIMAL,
        selected=sel, deferred_building_ids=[], spend_usd=sum(s.cost_usd for s in sel),
        benefit=sum(s.benefit for s in sel), needs_covered=0, needs_deferred=0,
    )


def run(profiles, rows, override, picks_base, picks_alt):
    raw = build_options(profiles, rows)
    rev = build_options(profiles, rows, [override])
    base = portfolio("pf-raw", "snap-raw", raw, picks_base)
    alt = portfolio("pf-rev", "snap-rev-1", rev, picks_alt)
    return compare_portfolios(base, alt, raw, rev, [], [override])


REPAIR_PICKS = [("BPS-124", OptionKind.REPAIR), ("BPS-123", OptionKind.REPAIR), ("BPS-058", OptionKind.REPAIR)]


def test_techboston_accepted_one_scope_change(profiles, rows, override):
    cmp = run(profiles, rows, override, REPAIR_PICKS, REPAIR_PICKS)
    want = ScenarioComparison(**load("scenario_comparison_techboston.json"))
    assert cmp.added == [] and cmp.removed == []
    assert len(cmp.scope_changes) == 1
    assert cmp.scope_changes[0] == want.scope_changes[0]
    assert cmp.scope_changes[0].delta_line_usd == 3_904_000
    assert cmp.cost_delta_usd == pytest.approx(want.cost_delta_usd)


@pytest.mark.parametrize("status", [ReviewStatus.REJECTED, ReviewStatus.PROPOSED, ReviewStatus.DEFERRED])
def test_techboston_not_accepted_no_scope_change(profiles, rows, override, status):
    o = override.model_copy(update={"status": status})
    cmp = run(profiles, rows, o, REPAIR_PICKS, REPAIR_PICKS)
    assert cmp.scope_changes == []
    assert cmp.cost_delta_usd == 0


def test_calculation_record_registered_and_verified(profiles, rows, override):
    calculations.clear()
    run(profiles, rows, override, REPAIR_PICKS, REPAIR_PICKS)
    rec = calculations.get(calculations.scope_change_calc_id("pf-rev", "BPS-124", "Boiler / heating plant"))
    want = load("calculation_record_techboston_delta.json")
    assert rec.value == want["value"] and rec.inputs == want["inputs"] and rec.formula == want["formula"]
    assert rec.verified and rec.snapshot_id == "snap-rev-1"


def test_added_removed(profiles, rows, override):
    cmp = run(profiles, rows, override, REPAIR_PICKS[:2], [REPAIR_PICKS[0], REPAIR_PICKS[2]])
    assert [s.building_id for s in cmp.added] == ["BPS-058"]
    assert [s.building_id for s in cmp.removed] == ["BPS-123"]
    assert [c.building_id for c in cmp.scope_changes] == ["BPS-124"]


def test_renovate_in_both_reports_coverage_change_without_cost(profiles, rows, override):
    picks = [("BPS-124", OptionKind.RENOVATE)]
    cmp = run(profiles, rows, override, picks, picks)
    assert len(cmp.scope_changes) == 1
    ch = cmp.scope_changes[0]
    assert (ch.system, ch.included_before, ch.included_after) == ("Boiler / heating plant", False, True)
    assert ch.delta_line_usd == 0 and ch.override_id == "ovr-tb-boiler"


def test_identical_plans_no_changes(profiles, rows, override):
    raw = build_options(profiles, rows)
    p = portfolio("a", "snap-raw", raw, REPAIR_PICKS)
    cmp = compare_portfolios(p, p, raw, raw)
    assert cmp.scope_changes == [] and cmp.added == [] and cmp.removed == [] and cmp.cost_delta_usd == 0


def test_option_switch_goes_to_added_and_removed(profiles, rows, override):
    base = [("BPS-124", OptionKind.REPAIR), ("BPS-058", OptionKind.REPAIR)]
    alt = [("BPS-124", OptionKind.RENOVATE), ("BPS-058", OptionKind.REPAIR)]
    cmp = run(profiles, rows, override, base, alt)
    assert [(s.building_id, s.option) for s in cmp.removed] == [("BPS-124", OptionKind.REPAIR)]
    assert [(s.building_id, s.option) for s in cmp.added] == [("BPS-124", OptionKind.RENOVATE)]
    assert cmp.scope_changes == []
