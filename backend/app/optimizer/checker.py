"""Independent portfolio checker (Person 2, P2-A).

Re-verifies a PortfolioResult from the raw inputs without using the solver's
matrices or candidate lists: budget, one option per building, forced and
excluded items, provisional options, mandatory coverage, and every reported
total (spend, benefit, scope, needs covered/deferred, deferred buildings).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.contracts import COVERAGE, CostScenario, InvestmentOption, OptionKind, PortfolioResult, SolverStatus
from app.optimizer.needs import NeedSet

USD_TOL = 1.0      # dollars
REL_TOL = 1e-9


@dataclass
class CheckReport:
    ok: bool
    violations: list[str]
    checks_run: int

    def summary(self) -> str:
        return "all checks passed" if self.ok else f"{len(self.violations)} violation(s): " + "; ".join(self.violations)


def _cost(o: InvestmentOption, scenario: CostScenario, msba: float) -> float | None:
    v = o.cost_low if scenario == CostScenario.LOW else o.cost_mid if scenario == CostScenario.MID else o.cost_high
    if v is None:
        return None
    return float(v) * (1.0 if o.option == OptionKind.REPAIR else (1.0 - msba))


def _close(a: float, b: float, abs_tol: float) -> bool:
    return abs(a - b) <= max(abs_tol, REL_TOL * max(abs(a), abs(b)))


def check_portfolio(
    result: PortfolioResult,
    options: list[InvestmentOption],
    needs: NeedSet,
    planning_building_ids: list[str] | None = None,
) -> CheckReport:
    v: list[str] = []
    n_checks = 0

    def check(cond: bool, msg: str) -> None:
        nonlocal n_checks
        n_checks += 1
        if not cond:
            v.append(msg)

    req = result.request
    planning = set(planning_building_ids) if planning_building_ids is not None else {o.building_id for o in options}
    opts = {(o.building_id, o.option): o for o in options}
    sel = result.selected

    if result.solver_status in (SolverStatus.INFEASIBLE, SolverStatus.ERROR):
        check(not sel, "an infeasible/error result must not carry a selection")
        check(bool(result.infeasible_reason), "an infeasible/error result must name a reason")
        return CheckReport(not v, v, n_checks)

    # one option per building, real non-provisional option, planning set only
    seen: set[str] = set()
    for s in sel:
        check(s.building_id not in seen, f"{s.building_id}: more than one option selected")
        seen.add(s.building_id)
        check(s.building_id in planning, f"{s.building_id}: not in the planning set")
        o = opts.get((s.building_id, OptionKind(s.option)))
        check(o is not None, f"{s.building_id} {s.option}: option does not exist")
        if o is None:
            continue
        check(not o.provisional, f"{s.building_id} {s.option}: provisional option selected")
        c = _cost(o, req.cost_scenario, req.msba_rate)
        check(c is not None and _close(c, s.cost_usd, USD_TOL),
              f"{s.building_id} {s.option}: cost {s.cost_usd} != option cost {c}")

        # scope and benefit recomputed from needs + COVERAGE
        bneeds = needs.for_building(s.building_id)
        cov = [n for n in bneeds if n.condition >= COVERAGE[OptionKind(s.option)]]
        check(sorted(n.system for n in cov) == sorted(s.scope_systems),
              f"{s.building_id} {s.option}: scope {sorted(s.scope_systems)} != recomputed {sorted(n.system for n in cov)}")
        check(_close(sum(n.value for n in cov), s.benefit, 1e-9),
              f"{s.building_id} {s.option}: benefit {s.benefit} != recomputed {sum(n.value for n in cov)}")
        # cross-check with the option builder's own scope (needs at/above the option's coverage)
        if o.scope_systems:
            missing = {n.system for n in cov} - set(o.scope_systems)
            check(not missing, f"{s.building_id} {s.option}: covered needs {sorted(missing)} absent from option.scope_systems")

    spend = sum(s.cost_usd for s in sel)
    check(spend <= req.budget_usd + 0.01, f"spend ${spend:,.0f} exceeds budget ${req.budget_usd:,.0f}")
    check(_close(spend, result.spend_usd, USD_TOL), f"reported spend {result.spend_usd} != sum of selections {spend}")
    check(_close(sum(s.benefit for s in sel), result.benefit, 1e-9), "reported benefit != sum of selections")

    chosen = {(s.building_id, OptionKind(s.option)) for s in sel}
    for b, o in req.forced:
        check((b, OptionKind(o)) in chosen, f"forced {b} {OptionKind(o).value} not selected")
    for b, o in req.excluded:
        check((b, OptionKind(o)) not in chosen, f"excluded {b} {OptionKind(o).value} selected")

    by_b = {s.building_id: OptionKind(s.option) for s in sel}
    covered_ids = set()
    plan_needs = [n for n in needs.needs if n.building_id in planning]
    for n in plan_needs:
        ok = n.building_id in by_b and n.condition >= COVERAGE[by_b[n.building_id]]
        if ok:
            covered_ids.add(n.id)
        if n.mandatory:
            check(ok, f"mandatory need {n.id} not covered")
    check(result.needs_covered == len(covered_ids), f"needs_covered {result.needs_covered} != {len(covered_ids)}")
    check(result.needs_deferred == len(plan_needs) - len(covered_ids),
          f"needs_deferred {result.needs_deferred} != {len(plan_needs) - len(covered_ids)}")
    check(sorted(result.deferred_building_ids) == sorted(planning - set(by_b)),
          "deferred_building_ids != planning buildings with no selection")
    return CheckReport(not v, v, n_checks)
