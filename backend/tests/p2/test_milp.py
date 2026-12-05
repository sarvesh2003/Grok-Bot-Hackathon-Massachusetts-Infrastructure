import json
import random
import time

import pytest

from app.contracts import (
    COST_RANGE,
    CostScenario,
    InvestmentOption,
    OptionKind,
    PortfolioRequest,
    SolverStatus,
)
from app.optimizer.brute import brute_force
from app.optimizer.checker import check_portfolio
from app.optimizer.milp import solve_portfolio
from app.optimizer.needs import DEFAULT_WEIGHTS, build_needs
from conftest import REPO
from p2_helpers import make_instance


def req(**kw):
    base = dict(snapshot_id="snap-test", budget_usd=100e6, weights=dict(DEFAULT_WEIGHTS))
    base.update(kw)
    return PortfolioRequest(**base)


def solve(options, r):
    needs = build_needs(options, r.weights)
    res, stats = solve_portfolio(options, r, needs)
    return res, needs, stats


# ---------------------------------------------------------------- brute force


def test_matches_brute_force_on_100_random_instances(rng):
    timings = []
    mismatches = []
    n_feasible = 0
    for t in range(100):
        nb = rng.randint(2, 5)
        opts = make_instance(rng, nb, provisional_rate=0.15)
        r = req(
            budget_usd=rng.uniform(5e6, 150e6),
            cost_scenario=rng.choice(list(CostScenario)),
            msba_rate=rng.choice([0.0, 0.0, 0.55]),
            weights={"severity": rng.uniform(0, 2), "life_safety": rng.uniform(0, 3), "hvac": rng.uniform(0, 2)},
        )
        if rng.random() < 0.3:
            o = rng.choice([o for o in opts if not o.provisional])
            r = r.model_copy(update={"forced": [(o.building_id, o.option)]})
        if rng.random() < 0.3:
            o = rng.choice(opts)
            r = r.model_copy(update={"excluded": [(o.building_id, o.option)]})
        t0 = time.perf_counter()
        res, needs, _ = solve(opts, r)
        t_milp = time.perf_counter() - t0
        t0 = time.perf_counter()
        bf = brute_force(opts, r, needs)
        t_bf = time.perf_counter() - t0
        timings.append((nb, t_milp, t_bf))
        assert check_portfolio(res, opts, needs).ok, check_portfolio(res, opts, needs).summary()
        if bf is None:
            if res.solver_status != SolverStatus.INFEASIBLE:
                mismatches.append((t, "brute infeasible, milp", res.solver_status))
            continue
        n_feasible += 1
        if res.solver_status != SolverStatus.OPTIMAL or abs(res.benefit - bf[0]) > 1e-6 * max(1, bf[0]):
            mismatches.append((t, res.solver_status, res.benefit, bf[0]))
        elif abs(res.spend_usd - bf[1]) > 1.0:
            mismatches.append((t, "tie-break spend", res.spend_usd, bf[1]))
    assert not mismatches, mismatches
    assert n_feasible >= 60
    print(f"\nbrute-force agreement: 100/100 ({n_feasible} feasible); "
          f"milp mean {sum(t[1] for t in timings) / 100 * 1000:.1f} ms, brute mean {sum(t[2] for t in timings) / 100 * 1000:.1f} ms")


# ---------------------------------------------------------------- behaviour


def test_full_size_instance_is_fast_and_checked(rng):
    opts = make_instance(rng, 111, provisional_rate=0.05)
    r = req(budget_usd=900e6)
    t0 = time.perf_counter()
    res, needs, stats = solve(opts, r)
    elapsed = time.perf_counter() - t0
    assert res.solver_status == SolverStatus.OPTIMAL
    assert check_portfolio(res, opts, needs).ok
    assert res.spend_usd <= 900e6
    assert elapsed < 10
    assert stats.n_vars == sum(1 for o in opts if not o.provisional)


def test_one_option_per_building_and_budget(rng):
    opts = make_instance(rng, 20)
    res, needs, _ = solve(opts, req(budget_usd=80e6))
    bs = [s.building_id for s in res.selected]
    assert len(bs) == len(set(bs))
    assert res.spend_usd <= 80e6
    assert sorted(res.deferred_building_ids) == sorted({o.building_id for o in opts} - set(bs))


def test_zero_budget_funds_nothing_without_mandatory_needs(rng):
    opts = make_instance(rng, 5)
    for o in opts:
        for l in o.lines:
            if l.condition == 5:
                l.condition = 4  # no mandatory needs
    res, needs, _ = solve(opts, req(budget_usd=0))
    assert res.solver_status == SolverStatus.OPTIMAL and res.selected == []
    assert res.needs_covered == 0 and res.needs_deferred == len(needs.needs)


def test_forced_and_excluded_respected(rng):
    opts = make_instance(rng, 8)
    target = next(o for o in opts if o.option == OptionKind.RENOVATE)
    banned = next(o for o in opts if o.option == OptionKind.REPAIR and o.building_id != target.building_id)
    r = req(budget_usd=500e6, forced=[(target.building_id, target.option)], excluded=[(banned.building_id, banned.option)])
    res, needs, _ = solve(opts, r)
    assert res.solver_status == SolverStatus.OPTIMAL
    chosen = {(s.building_id, s.option) for s in res.selected}
    assert (target.building_id, OptionKind.RENOVATE) in chosen
    assert (banned.building_id, OptionKind.REPAIR) not in chosen
    assert check_portfolio(res, opts, needs).ok


def test_mandatory_needs_are_covered(rng):
    opts = make_instance(rng, 15)
    res, needs, _ = solve(opts, req(budget_usd=900e6))
    mand = [n for n in needs.needs if n.mandatory]
    assert mand, "instance should have mandatory needs"
    by_b = {s.building_id: s for s in res.selected}
    for n in mand:
        assert n.building_id in by_b and n.system in by_b[n.building_id].scope_systems


def test_tie_break_prefers_lower_spend():
    # Two identical buildings' worth of benefit: renovate covers the same needs as repair (no condition-3 needs)
    from p2_helpers import SYSTEMS
    from app.contracts import CostLine, SystemLine
    lines = [SystemLine(system=s, condition=4 if s == "Roof" else 1, in_scope=s == "Roof", cost_line=CostLine.REPAIR, cost_usd=1e6)
             for s in SYSTEMS]
    opts = [
        InvestmentOption(building_id="B", option=OptionKind.REPAIR, scope_systems=["Roof"], lines=lines,
                         cost_low=1e6, cost_mid=2e6, cost_high=3e6, cost_basis="t", coverage_assumption="t"),
        InvestmentOption(building_id="B", option=OptionKind.RENOVATE, scope_systems=["Roof"],
                         cost_low=5e6, cost_mid=6e6, cost_high=7e6, cost_basis="t", coverage_assumption="t"),
    ]
    res, _, _ = solve(opts, req(budget_usd=10e6))
    assert [(s.option, s.cost_usd) for s in res.selected] == [(OptionKind.REPAIR, 2e6)]


# ---------------------------------------------------------------- infeasibility: explicit, never relaxed


def test_infeasible_budget_names_shortfall(rng):
    opts = make_instance(rng, 10)
    res, needs, _ = solve(opts, req(budget_usd=1e6))
    assert any(n.mandatory for n in needs.needs)
    assert res.solver_status == SolverStatus.INFEASIBLE
    assert res.selected == [] and res.spend_usd == 0
    assert "budget" in res.infeasible_reason and "short $" in res.infeasible_reason


def test_forced_over_budget_is_infeasible(rng):
    opts = make_instance(rng, 3)
    big = max((o for o in opts if o.option == OptionKind.REPLACE), key=lambda o: o.cost_mid)
    res, _, _ = solve(opts, req(budget_usd=big.cost_mid - 1, forced=[(big.building_id, big.option)]))
    assert res.solver_status == SolverStatus.INFEASIBLE and res.selected == []


def test_forced_and_excluded_conflict_named(rng):
    opts = make_instance(rng, 3)
    o = opts[1]
    res, _, _ = solve(opts, req(forced=[(o.building_id, o.option)], excluded=[(o.building_id, o.option)]))
    assert res.solver_status == SolverStatus.INFEASIBLE
    assert "also excluded" in res.infeasible_reason


def test_two_forced_options_same_building(rng):
    opts = make_instance(rng, 2)
    res, _, _ = solve(opts, req(budget_usd=1e9, forced=[("T-000", OptionKind.REPAIR), ("T-000", OptionKind.RENOVATE)]))
    assert res.solver_status == SolverStatus.INFEASIBLE and "at most one option" in res.infeasible_reason


def test_forced_provisional_option_infeasible(rng):
    opts = make_instance(rng, 3, provisional_rate=1.0)
    p = next(o for o in opts if o.provisional)
    res, _, _ = solve(opts, req(budget_usd=1e9, forced=[(p.building_id, p.option)]))
    assert res.solver_status == SolverStatus.INFEASIBLE and "provisional" in res.infeasible_reason


def test_mandatory_need_with_all_covering_options_excluded(rng):
    opts = make_instance(rng, 12)
    needs = build_needs(opts, DEFAULT_WEIGHTS)
    m = next(n for n in needs.needs if n.mandatory)
    ex = [(o.building_id, o.option) for o in opts if o.building_id == m.building_id]
    res, _, _ = solve(opts, req(budget_usd=1e9, excluded=ex))
    assert res.solver_status == SolverStatus.INFEASIBLE and m.id in res.infeasible_reason


def test_provisional_options_never_selected(rng):
    opts = make_instance(rng, 10, provisional_rate=0.5)
    res, needs, _ = solve(opts, req(budget_usd=2e9))
    prov = {(o.building_id, o.option) for o in opts if o.provisional}
    assert not prov & {(s.building_id, s.option) for s in res.selected}


def test_missing_condition_is_reported_not_zero(rng):
    opts = make_instance(rng, 4, missing_rate=0.2)
    needs = build_needs(opts, DEFAULT_WEIGHTS)
    assert needs.missing and all("condition missing" in v for v in needs.missing.values())


def test_msba_reduces_major_project_cost_only(rng):
    opts = make_instance(rng, 1)
    res, _, _ = solve(opts, req(budget_usd=1e9, msba_rate=0.55, forced=[("T-000", OptionKind.REPLACE)]))
    rep = next(o for o in opts if o.option == OptionKind.REPLACE)
    assert res.selected[0].cost_usd == pytest.approx(rep.cost_mid * 0.45)
    res2, _, _ = solve(opts, req(budget_usd=1e9, msba_rate=0.55, forced=[("T-000", OptionKind.REPAIR)]))
    assert res2.selected[0].cost_usd == pytest.approx(opts[0].cost_mid)


# ---------------------------------------------------------------- checker catches tampering


def test_checker_catches_tampered_results(rng):
    opts = make_instance(rng, 12)
    r = req(budget_usd=200e6)
    res, needs, _ = solve(opts, r)
    assert check_portfolio(res, opts, needs).ok and res.selected

    over = res.model_copy(update={"request": r.model_copy(update={"budget_usd": res.spend_usd - 10})})
    assert not check_portfolio(over, opts, needs).ok

    s0 = res.selected[0]
    dup = res.model_copy(update={"selected": res.selected + [s0.model_copy(update={"option": OptionKind.REPLACE})]})
    assert not check_portfolio(dup, opts, needs).ok

    cheap = res.model_copy(update={"selected": [s0.model_copy(update={"cost_usd": s0.cost_usd / 2})] + res.selected[1:]})
    assert not check_portfolio(cheap, opts, needs).ok

    inflated = res.model_copy(update={"benefit": res.benefit + 1})
    assert not check_portfolio(inflated, opts, needs).ok

    wrong_scope = res.model_copy(update={"selected": [s0.model_copy(update={"scope_systems": s0.scope_systems + ["Lighting"]})] + res.selected[1:]})
    assert not check_portfolio(wrong_scope, opts, needs).ok

    m = next(n for n in needs.needs if n.mandatory)
    dropped = res.model_copy(update={"selected": [s for s in res.selected if s.building_id != m.building_id]})
    assert not check_portfolio(dropped, opts, needs).ok


# ---------------------------------------------------------------- real-data fixtures (TechBoston)


def _fixture(name):
    return [InvestmentOption.model_validate(o) for o in json.loads((REPO / "fixtures" / name).read_text(encoding="utf-8"))]


def test_techboston_override_raises_benefit_and_pulls_boiler_into_scope():
    raw, rev = _fixture("investment_options_BPS-124_raw.json"), _fixture("investment_options_BPS-124_corrected.json")
    r = req(budget_usd=900e6, forced=[("BPS-124", OptionKind.REPAIR)])
    a, na, _ = solve(raw, r)
    b, nb, _ = solve(rev, r)
    assert check_portfolio(a, raw, na).ok and check_portfolio(b, rev, nb).ok
    assert "Boiler / heating plant" not in a.selected[0].scope_systems
    assert "Boiler / heating plant" in b.selected[0].scope_systems
    # Two different TechBoston numbers; never mix them up:
    #   raw line delta  = REPLACEMENT_COST_USD - REPAIR_COST_USD = 4,109,000 - 205,000 = +$3,904,000 (unmultiplied;
    #                     ScopeChange.delta_line_usd, the "+$3.90M line item" in the callout)
    #   mid plan cost   = line delta x COST_RANGE[mid] 1.125 = +$4,392,000 (what Selection.cost_usd and spend move by;
    #                     ScopeChange.delta_mid_usd). Range: x0.9 = +$3,513,600 (low) to x1.35 = +$5,270,400 (high).
    raw_line_delta_usd = 3_904_000
    mid_plan_cost_delta_usd = raw_line_delta_usd * COST_RANGE[CostScenario.MID]
    assert mid_plan_cost_delta_usd == pytest.approx(4_392_000)
    assert b.selected[0].cost_usd - a.selected[0].cost_usd == pytest.approx(mid_plan_cost_delta_usd)
    assert b.spend_usd - a.spend_usd == pytest.approx(mid_plan_cost_delta_usd)
    assert b.benefit > a.benefit
