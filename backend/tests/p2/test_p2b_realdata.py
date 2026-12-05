"""P2-B on the real data through Person 1's data module. Skips until it is merged
and GROKATHON_DATA points at the organizers' data."""

import pytest

from app.contracts import CostLine, OptionKind, OverrideProposal, ReviewStatus
from app.optimizer import sources
from app.optimizer.options import build_options, build_repair_option, option_kind, repair_check


@pytest.fixture(scope="module")
def real():
    try:
        return sources.planning_profiles(), sources.cost_option_rows()
    except Exception as e:  # DataUnavailable, missing env, etc.
        pytest.skip(f"real data not available: {e}")


def test_111_occupied_schools(real):
    profiles, _ = real
    assert len(profiles) == 111
    assert all(len(p.systems) == 18 for p in profiles)


def test_repair_option_reproduces_organizers_within_0_4pct(real):
    profiles, rows = real
    repair_rows = {r.building_id: r for r in rows if option_kind(r.option) == OptionKind.REPAIR}
    devs = {p.building_id: repair_check(build_repair_option(p), repair_rows.get(p.building_id)) for p in profiles}
    missing = [b for b, d in devs.items() if d is None]
    assert not missing, f"no comparable organizers' figure for {missing}"
    worst = max(devs, key=devs.get)
    assert devs[worst] <= 0.004, f"{worst} off by {devs[worst]:.4%}"


def test_techboston_boiler_override_on_real_rows(real):
    profiles, _ = real
    tb = next(p for p in profiles if p.building_id == "BPS-124")
    boiler = next(s for s in tb.systems if s.system.startswith("Boiler"))
    ovr = OverrideProposal(
        id="test-ovr", building_id="BPS-124", system=boiler.system, field="condition", original=str(boiler.condition),
        proposed="5", proposed_condition=5, proposed_cost_line=CostLine.REPLACEMENT, evidence_ids=[], reason="test",
        uncertainty="test", status=ReviewStatus.ACCEPTED,
    )
    raw, rev = build_repair_option(tb), build_repair_option(tb, [ovr])
    assert boiler.system not in raw.scope_systems and boiler.system in rev.scope_systems
    total = lambda o: sum(l.cost_usd for l in o.lines)  # noqa: E731
    assert total(rev) - total(raw) == 3_904_000


def test_all_options_build(real):
    profiles, rows = real
    opts = build_options(profiles, rows)
    assert len(opts) == 4 * len(profiles)
