"""Capital portfolio MILP (Person 2, P2-A).

    maximize   sum(benefit[i,j] * x[i,j])
    subject to sum(cost[i,j] * x[i,j]) <= budget
               sum_j x[i,j] <= 1                         for each building i
               sum(x[i,j] : option j covers need k) >= 1  for each mandatory need k
               x[i,j] = 1 for forced, x[i,j] = 0 for excluded
               x[i,j] in {0,1}

Ties in benefit are broken by a second solve that minimizes spend at the optimal
benefit (deterministic, no epsilon weights). Constraints are never relaxed: an
infeasible request returns solver_status=infeasible, no selection, and a reason.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from app.contracts import (
    CostScenario,
    InvestmentOption,
    OptionKind,
    PortfolioRequest,
    PortfolioResult,
    Selection,
    SolverStatus,
)
from app.optimizer.needs import Need, NeedSet, build_needs, covers

SCALE = 1e-3          # costs enter the matrix in $K: conditioning without losing cents to solver tolerances
TIME_LIMIT_S = 30.0


def option_cost(opt: InvestmentOption, scenario: CostScenario, msba_rate: float) -> float | None:
    """Cost the budget sees; None = unknown.

    ASSUMPTION (confirmed by the team, shown in the UI): MSBA reimbursement applies only to renovate,
    addition/renovation and replace, never to repair; the default msba_rate is 0 (no MSBA money).
    """
    gross = {CostScenario.LOW: opt.cost_low, CostScenario.MID: opt.cost_mid, CostScenario.HIGH: opt.cost_high}[scenario]
    if gross is None:
        return None
    if opt.option == OptionKind.REPAIR or not msba_rate:
        return float(gross)
    return float(gross) * (1.0 - msba_rate)


@dataclass
class Candidate:
    building_id: str
    option: OptionKind
    cost: float
    benefit: float
    covered: list[Need]


@dataclass
class SolveStats:
    n_vars: int = 0
    n_mandatory: int = 0
    seconds: float = 0.0
    message: str = ""


def _candidates(options: list[InvestmentOption], needs: NeedSet, req: PortfolioRequest):
    """Eligible (building, option) pairs plus the reasons any option was left out."""
    by_b: dict[str, list[Need]] = {}
    for n in needs.needs:
        by_b.setdefault(n.building_id, []).append(n)
    cands: list[Candidate] = []
    unavailable: dict[tuple[str, OptionKind], str] = {}
    seen: set[tuple[str, OptionKind]] = set()
    for o in sorted(options, key=lambda o: (o.building_id, list(OptionKind).index(o.option))):
        key = (o.building_id, o.option)
        if key in seen:
            raise ValueError(f"duplicate option {key}")
        seen.add(key)
        cost = option_cost(o, req.cost_scenario, req.msba_rate)
        if o.provisional or cost is None:
            unavailable[key] = "provisional: cost not in the data"
            continue
        cov = [n for n in by_b.get(o.building_id, []) if covers(o.option, n.condition)]
        cands.append(Candidate(o.building_id, o.option, cost, sum(n.value for n in cov), cov))
    return cands, unavailable


def _solve(c, A_rows, lb, ub, bounds_lb, bounds_ub, time_limit):
    cons = [LinearConstraint(np.array(A_rows), np.array(lb), np.array(ub))] if A_rows else []
    return milp(
        c=np.asarray(c, dtype=float),
        constraints=cons,
        integrality=np.ones(len(c)),
        bounds=Bounds(np.asarray(bounds_lb, float), np.asarray(bounds_ub, float)),
        options={"time_limit": time_limit, "disp": False},
    )


def solve_portfolio(
    options: list[InvestmentOption],
    request: PortfolioRequest,
    needs: NeedSet | None = None,
    planning_building_ids: list[str] | None = None,
    result_id: str | None = None,
    time_limit: float = TIME_LIMIT_S,
) -> tuple[PortfolioResult, SolveStats]:
    t0 = time.perf_counter()
    needs = needs if needs is not None else build_needs(options, request.weights)
    planning = sorted(set(planning_building_ids) if planning_building_ids is not None else {o.building_id for o in options})
    plan_set = set(planning)
    options = [o for o in options if o.building_id in plan_set]
    needs = NeedSet([n for n in needs.needs if n.building_id in plan_set], needs.missing)
    stats = SolveStats()
    rid = result_id or f"pf-{uuid.uuid4().hex[:10]}"

    def done(status, selected=(), reason=None) -> tuple[PortfolioResult, SolveStats]:
        sel_b = {s.building_id for s in selected}
        covered = {f"{s.building_id}/{x}" for s in selected for x in s.scope_systems}
        stats.seconds = time.perf_counter() - t0
        return (
            PortfolioResult(
                id=rid, request=request, solver_status=status, selected=list(selected),
                deferred_building_ids=[b for b in planning if b not in sel_b],
                spend_usd=float(sum(s.cost_usd for s in selected)),
                benefit=float(sum(s.benefit for s in selected)),
                needs_covered=len(covered), needs_deferred=len(needs.needs) - len(covered),
                infeasible_reason=reason,
            ),
            stats,
        )

    try:
        cands, unavailable = _candidates(options, needs, request)
    except ValueError as e:
        return done(SolverStatus.ERROR, reason=str(e))

    idx = {(c.building_id, c.option): k for k, c in enumerate(cands)}
    n = len(cands)
    stats.n_vars = n

    # --- forced / excluded: explicit conflicts first, named precisely
    forced = [(b, OptionKind(o)) for b, o in request.forced]
    excluded = {(b, OptionKind(o)) for b, o in request.excluded}
    problems = []
    for b, o in forced:
        if b not in plan_set:
            problems.append(f"forced {b} {o.value}: not an occupied school in the planning set")
        elif (b, o) in excluded:
            problems.append(f"forced {b} {o.value} is also excluded")
        elif (b, o) in unavailable:
            problems.append(f"forced {b} {o.value} is {unavailable[(b, o)]}")
        elif (b, o) not in idx:
            problems.append(f"forced {b} {o.value}: no such option")
    fb = [b for b, _ in forced]
    for b in sorted({b for b in fb if fb.count(b) > 1}):
        problems.append(f"forced two options for {b}; at most one option per building")
    if problems:
        return done(SolverStatus.INFEASIBLE, reason="; ".join(problems))

    lo = np.zeros(n)
    hi = np.ones(n)
    for k, c in enumerate(cands):
        if (c.building_id, c.option) in excluded:
            hi[k] = 0
    for key in forced:
        lo[idx[key]] = 1

    # --- mandatory needs: each must be coverable by some allowed option
    mand = [nd for nd in needs.needs if nd.mandatory]
    stats.n_mandatory = len(mand)
    mand_rows = []
    for nd in mand:
        row = np.zeros(n)
        for k, c in enumerate(cands):
            if c.building_id == nd.building_id and covers(c.option, nd.condition) and hi[k] > 0:
                row[k] = 1
        if not row.any():
            problems.append(f"mandatory need {nd.id} (condition {nd.condition}) has no allowed option that covers it")
        mand_rows.append(row)
    if problems:
        return done(SolverStatus.INFEASIBLE, reason="; ".join(problems))

    if n == 0:
        return done(SolverStatus.OPTIMAL)

    cost = np.array([c.cost for c in cands]) * SCALE
    benefit = np.array([c.benefit for c in cands])
    budget = request.budget_usd * SCALE

    rows, rlo, rhi = [cost], [-np.inf], [budget]
    buildings = sorted({c.building_id for c in cands})
    for b in buildings:
        rows.append(np.array([1.0 if c.building_id == b else 0.0 for c in cands]))
        rlo.append(-np.inf)
        rhi.append(1.0)
    for r in mand_rows:
        rows.append(r)
        rlo.append(1.0)
        rhi.append(np.inf)

    res = _solve(-benefit, rows, rlo, rhi, lo, hi, time_limit)
    stats.message = res.message
    if res.status == 2:
        return done(SolverStatus.INFEASIBLE, reason=_diagnose(cost, rows, rlo, rhi, lo, hi, budget, time_limit))
    if res.x is None:
        return done(SolverStatus.ERROR, reason=f"solver returned no plan: {res.message}")
    status = SolverStatus.OPTIMAL if res.status == 0 else SolverStatus.FEASIBLE
    x = res.x

    # --- stage 2: same benefit, least spend (deterministic tie-break)
    if res.status == 0:
        best = float(benefit @ np.round(x))
        tol = 1e-7 * max(1.0, abs(best))
        res2 = _solve(cost, rows + [benefit], rlo + [best - tol], rhi + [np.inf], lo, hi, time_limit)
        if res2.status == 0 and res2.x is not None:
            x = res2.x

    chosen = [cands[k] for k in range(n) if x[k] > 0.5]
    exact = sum(c.cost for c in chosen)
    if exact > request.budget_usd + 0.01:
        # Solver tolerance let spend slip past the budget: refuse rather than present it.
        return done(SolverStatus.ERROR, reason=f"solver plan exceeds budget by ${exact - request.budget_usd:,.2f} (tolerance)")
    selected = [
        Selection(
            building_id=c.building_id, option=c.option, cost_usd=c.cost, benefit=c.benefit,
            scope_systems=sorted(nd.system for nd in c.covered),
        )
        for c in chosen
    ]
    return done(status, selected)


def _diagnose(cost, rows, rlo, rhi, lo, hi, budget, time_limit) -> str:
    """Name the binding conflict. Diagnostic solves only; never returns a relaxed plan."""
    n = len(cost)
    # Without the budget row: if still infeasible, forced + mandatory + one-per-building conflict.
    r = _solve(np.zeros(n), rows[1:], rlo[1:], rhi[1:], lo, hi, time_limit)
    if r.status == 2:
        return "forced items, exclusions and mandatory needs cannot all hold with at most one option per building"
    # Budget is binding: least cost that meets forced + mandatory.
    r = _solve(rows[0], rows[1:], rlo[1:], rhi[1:], lo, hi, time_limit)
    if r.status == 0 and r.x is not None:
        need = float(rows[0] @ np.round(r.x)) / SCALE
        return (
            f"budget: meeting every mandatory need and forced item costs at least ${need:,.0f}, "
            f"more than the ${budget / SCALE:,.0f} budget (short ${need - budget / SCALE:,.0f})"
        )
    return "infeasible (budget with mandatory needs and forced items)"
