"""P2-B on the real data through Person 1's data module. Skips until it is merged
and GROKATHON_DATA points at the organizers' data."""

import pytest

from app.contracts import CostLine, OptionKind, OverrideProposal, ReviewStatus
from app.optimizer import sources
from app.contracts import PortfolioRequest
from app.optimizer import portfolio_service
from app.optimizer.compare import compare_portfolios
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


def _tb_boiler_override(profiles, status):
    tb = next(p for p in profiles if p.building_id == "BPS-124")
    boiler = next(s for s in tb.systems if s.system.startswith("Boiler"))
    return OverrideProposal(
        id="test-ovr", building_id="BPS-124", system=boiler.system, field="condition", original=str(boiler.condition),
        proposed="5", proposed_condition=5, proposed_cost_line=CostLine.REPLACEMENT, evidence_ids=[], reason="test",
        uncertainty="test", status=status,
    )


@pytest.mark.parametrize("weights", [{"severity": 1}, {"severity": 1, "life_safety": 1, "hvac": 1}])
@pytest.mark.parametrize("status", [ReviewStatus.ACCEPTED, ReviewStatus.REJECTED])
def test_acceptance_techboston_scope_change_at_900m(real, weights, status):
    """SPEC acceptance: accepted -> exactly one scope change, at BPS-124, +3,904,000; rejected -> none."""
    profiles, rows = real
    ovr = _tb_boiler_override(profiles, status)
    raw, rev = build_options(profiles, rows), build_options(profiles, rows, [ovr])
    r1 = portfolio_service.run_portfolio(PortfolioRequest(snapshot_id="raw", weights=weights), options=raw)
    r2 = portfolio_service.run_portfolio(PortfolioRequest(snapshot_id="rev", weights=weights), options=rev)
    assert r1.check.ok and r2.check.ok
    assert "BPS-124" in {s.building_id for s in r1.result.selected}
    cmp = compare_portfolios(r1.result, r2.result, raw, rev, [], [ovr], record=False)
    if status == ReviewStatus.ACCEPTED:
        assert len(cmp.scope_changes) == 1
        ch = cmp.scope_changes[0]
        assert (ch.building_id, ch.included_before, ch.included_after) == ("BPS-124", False, True)
        assert ch.delta_line_usd == 3_904_000 and ch.override_id == "test-ovr"
        assert ch.delta_low_usd == pytest.approx(3_513_600) and ch.delta_high_usd == pytest.approx(5_270_400)
    else:
        assert cmp.scope_changes == [] and cmp.added == [] and cmp.removed == []


def test_stress_at_900m_real(real, monkeypatch):
    """Original 900M plan re-priced at high cost, no MSBA: shortfall reported; re-plan fits the budget."""
    from app.optimizer import scenarios, stress

    profiles, rows = real
    opts = build_options(profiles, rows)
    base = portfolio_service.run_portfolio(PortfolioRequest(snapshot_id="raw", weights={"severity": 1}), options=opts)
    monkeypatch.setattr(sources, "snapshot_overrides", lambda s: [])
    monkeypatch.setattr(scenarios, "_portfolio_service", lambda: portfolio_service)
    out = stress.stress(base.result.id)
    assert out.original_spend_at_stress_usd > base.result.spend_usd
    assert out.shortfall_usd == pytest.approx(max(0.0, out.original_spend_at_stress_usd - 900_000_000))
    assert out.result.solver_status.value in ("optimal", "infeasible")
    if out.comparison is not None:
        assert out.result.spend_usd <= 900_000_000 + 1


@pytest.mark.parametrize("weights", [{"severity": 1, "life_safety": 2, "hvac": 1.5}, {"severity": 1}])
def test_condition_4_agent_shape_drops_techboston_at_900m(real, weights):
    """Documented behaviour, not a target: with condition 4 (+ replacement line) TB's repair option costs more
    for the same benefit per dollar, so the solver funds another school instead -> no scope change.
    The demo must use the condition-5 proposal (lane-1 /api/conflicts) for the Scope Changed callout."""
    profiles, rows = real
    ovr = _tb_boiler_override(profiles, ReviewStatus.ACCEPTED).model_copy(update={"proposed_condition": 4, "proposed": "4"})
    raw, rev = build_options(profiles, rows), build_options(profiles, rows, [ovr])
    r1 = portfolio_service.run_portfolio(PortfolioRequest(snapshot_id="raw", weights=weights), options=raw)
    r2 = portfolio_service.run_portfolio(PortfolioRequest(snapshot_id="rev", weights=weights), options=rev)
    assert "BPS-124" in {s.building_id for s in r1.result.selected}
    assert "BPS-124" not in {s.building_id for s in r2.result.selected}
    cmp = compare_portfolios(r1.result, r2.result, raw, rev, [], [ovr], record=False)
    assert cmp.scope_changes == [] and "BPS-124" in {s.building_id for s in cmp.removed}
