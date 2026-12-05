"""P2-B: bottom-up options, against the real-data fixtures (no DB access)."""

import json
from pathlib import Path

import pytest

from app.contracts import (
    BuildingProfile,
    CostLine,
    InvestmentOption,
    OptionKind,
    OverrideProposal,
    ReviewStatus,
)
from app.optimizer.options import (
    CostOptionRow,
    build_options,
    build_repair_option,
    build_table_option,
    option_kind,
    repair_check,
)

FIX = Path(__file__).resolve().parents[3] / "fixtures"


def load(name):
    return json.loads((FIX / name).read_text())


@pytest.fixture
def tb() -> BuildingProfile:
    return next(BuildingProfile(**p) for p in load("building_profiles.json") if p["building_id"] == "BPS-124")


@pytest.fixture
def accepted() -> OverrideProposal:
    return OverrideProposal(**load("override_accepted_techboston.json"))


@pytest.fixture
def tb_rows() -> list[CostOptionRow]:
    names = {
        "repair": "Repair: Poor/Critical systems only",
        "renovate": "Renovate in place",
        "add_renovate": "Addition / renovation",
        "replace": "Replace (new building)",
    }
    return [
        CostOptionRow("BPS-124", names[o["option"]], o["cost_low"], o["cost_high"])
        for o in load("investment_options_BPS-124_raw.json")
    ]


def strip(o: InvestmentOption) -> dict:
    d = o.model_dump(mode="json")
    d.pop("cost_basis")
    d["scope_systems"] = sorted(d["scope_systems"])  # fixture keeps DB row order
    return d


def test_raw_options_match_fixture(tb, tb_rows):
    got = build_options([tb], tb_rows)
    want = [InvestmentOption(**o) for o in load("investment_options_BPS-124_raw.json")]
    assert [strip(o) for o in got] == [strip(o) for o in want]


def test_corrected_repair_matches_fixture(tb, accepted):
    got = build_repair_option(tb, [accepted])
    want = InvestmentOption(**load("investment_options_BPS-124_corrected.json")[0])
    assert strip(got) == strip(want)
    boiler = next(l for l in got.lines if l.system == "Boiler / heating plant")
    assert boiler.in_scope and boiler.cost_line == CostLine.REPLACEMENT
    assert boiler.override_id == "ovr-tb-boiler"
    assert "ovr-tb-boiler" in got.cost_basis


def test_override_pulls_into_renovate_scope(tb, tb_rows, accepted):
    raw = build_table_option(tb, OptionKind.RENOVATE, tb_rows[1])
    rev = build_table_option(tb, OptionKind.RENOVATE, tb_rows[1], [accepted])
    assert "Boiler / heating plant" not in raw.scope_systems
    assert "Boiler / heating plant" in rev.scope_systems
    assert (rev.cost_low, rev.cost_high) == (raw.cost_low, raw.cost_high)


@pytest.mark.parametrize("status", [ReviewStatus.PROPOSED, ReviewStatus.REJECTED, ReviewStatus.DEFERRED, ReviewStatus.ESCALATED])
def test_only_accepted_overrides_apply(tb, accepted, status):
    o = accepted.model_copy(update={"status": status})
    assert strip(build_repair_option(tb, [o])) == strip(build_repair_option(tb))


def test_source_profile_not_mutated(tb, accepted):
    before = tb.model_dump()
    build_options([tb], [], [accepted])
    assert tb.model_dump() == before


def test_missing_repair_cost_is_provisional_not_zero(tb):
    systems = [s.model_copy(update={"repair_cost_usd": None}) if s.system == "Roof" else s for s in tb.systems]
    o = build_repair_option(tb.model_copy(update={"systems": systems}))
    assert o.provisional and o.cost_low is None and o.cost_mid is None and o.cost_high is None
    assert "Roof" in o.cost_basis


def test_missing_replacement_cost_under_override_is_provisional(tb, accepted):
    systems = [
        s.model_copy(update={"replacement_cost_usd": None}) if s.system == accepted.system else s for s in tb.systems
    ]
    o = build_repair_option(tb.model_copy(update={"systems": systems}), [accepted])
    assert o.provisional and o.cost_mid is None


def test_missing_table_row_is_provisional(tb):
    o = build_table_option(tb, OptionKind.REPLACE, None)
    assert o.provisional and o.cost_low is None


def test_unknown_option_name_raises():
    with pytest.raises(ValueError):
        option_kind("Demolish")


def test_override_for_unknown_system_raises(tb, accepted):
    with pytest.raises(ValueError):
        build_repair_option(tb, [accepted.model_copy(update={"system": "Moat"})])


def test_repair_check_within_tolerance(tb, tb_rows):
    # Fixture's repair row is our own output, so deviation is ~0.
    assert repair_check(build_repair_option(tb), tb_rows[0]) == pytest.approx(0, abs=1e-9)
    assert repair_check(build_repair_option(tb), None) is None


def test_all_case_profiles_build(tb_rows):
    profiles = [BuildingProfile(**p) for p in load("building_profiles.json")]
    opts = build_options(profiles, tb_rows)
    assert len(opts) == 4 * len(profiles)
    for o in opts:
        if o.option == OptionKind.REPAIR:
            assert len(o.lines) == 18
        elif o.building_id != "BPS-124":
            assert o.provisional  # no cost rows supplied for them here
