"""Evaluation suites for the optimizer and the four demo cases (Person 2, P2-A; task #40).

P3-B serves these at GET /api/eval (app/agent/evals.py) next to the AI suites.

Every suite is measured when called: real data through Person 1's data module and
P2-B's options builder, real solver runs, real checker results. Nothing is cached
or copied from a fixture. Read-only: overrides under test are built in memory and
never written to the app database; solver runs are not stored in portfolio_service.

EXPECTED values below are assertions about the data (as in tests), never inputs
to planning. If a dependency is missing, the suite says so (skipped=True, total=0)
instead of passing.

Suite shape: {name, description, passed, total, failures: list[str|dict], measured_at,
              sample: str (one-line summary of what was measured), details: dict (full
              measured values), seconds, skipped, note}
"""

from __future__ import annotations

import random
import re
import time
from datetime import datetime, timezone
from statistics import median
from typing import Any, Callable

from app.contracts import (
    COST_RANGE,
    CostLine,
    CostScenario,
    InvestmentOption,
    OptionKind,
    OverrideProposal,
    PortfolioRequest,
    PortfolioResult,
    ReviewStatus,
    SolverStatus,
)
from app.optimizer.brute import brute_force
from app.optimizer.checker import check_portfolio
from app.optimizer.milp import solve_portfolio
from app.optimizer.needs import DEFAULT_WEIGHTS, SYSTEM_GROUPS, build_needs

Suite = dict[str, Any]

BOILER = "Boiler / heating plant"
CONTROLS = "Controls / building automation"
DISTRIBUTION = "Heating distribution (piping, radiators)"
ROOF = "Roof"

#: Assertions about the published data (CLAUDE.md demo cases). Never used as planning inputs.
EXPECTED = {
    "quincy": {"building_id": "BPS-123", "conditions": {CONTROLS: 5, DISTRIBUTION: 4, BOILER: 2}, "boiler_normal_tickets": 53},
    "techboston": {"building_id": "BPS-124", "boiler_condition": 2, "failure_tickets": 171,
                   "line_delta_usd": 3_904_000.0, "budget_usd": 900_000_000.0},
    "bla": {"building_id": "BPS-049", "table": {"condition": "2", "installed": "2016"}, "pdf": {"condition": "4", "installed": "1998"}},
    "capacity": {"BPS-101": (1518, 1158), "BPS-058": (39, 84)},
}
BOILER_NORMAL = re.compile(r"boiler running normally", re.I)
BOILER_FAILURE = re.compile(r"boiler.*down|no heat|flame failure|lockout", re.I)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _suite(name: str, fn: Callable[[], tuple[int, int, list, dict, str | None]]) -> Suite:
    """Run one suite; an exception is reported as a failed suite, never hidden."""
    t0 = time.perf_counter()
    try:
        passed, total, failures, sample, note = fn()
        skipped = False
    except _Skip as e:
        passed, total, failures, sample, note, skipped = 0, 0, [], {}, str(e), True
    except Exception as e:  # noqa: BLE001 - surface every error as a failure
        passed, total, failures, sample, note, skipped = 0, 1, [f"{type(e).__name__}: {e}"], {}, "suite raised", False
    return {
        "name": name, "description": note or name, "passed": passed, "total": total, "failures": failures,
        "measured_at": _now(), "sample": _summary(sample, skipped, note), "details": sample,
        "seconds": round(time.perf_counter() - t0, 3), "skipped": skipped, "note": note,
    }


def _summary(details: dict, skipped: bool, note: str | None) -> str:
    """One-line sample summary: top-level scalars as k=v, collections as their sizes."""
    if skipped:
        return f"skipped: {note}"
    bits = []
    for k, v in details.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            bits.append(f"{k}={v}")
        elif isinstance(v, (list, dict)):
            bits.append(f"{k}: {len(v)} item(s)")
    return "; ".join(bits)


class _Skip(RuntimeError):
    pass


# ----------------------------------------------------------------------------- real data


class _Data:
    """Real planning inputs, loaded once per call."""

    def __init__(self) -> None:
        try:
            from app.data import planning_building_ids
            from app.optimizer import sources
            from app.optimizer.options import build_options
        except ImportError as e:
            raise _Skip(f"data module or options builder not available: {e}") from e
        try:
            self.profiles = sources.planning_profiles()
            self.cost_rows = sources.cost_option_rows()
            self.planning = list(planning_building_ids())
        except Exception as e:  # DataUnavailable / DataUnavailableError
            raise _Skip(f"real data unavailable (set GROKATHON_DATA): {e}") from e
        self.build_options = build_options
        self.raw = build_options(self.profiles, self.cost_rows, [])
        self.by_id = {p.building_id: p for p in self.profiles}

    def options(self, overrides: list[OverrideProposal]) -> list[InvestmentOption]:
        return self.raw if not overrides else self.build_options(self.profiles, self.cost_rows, overrides)

    def solve(self, options, budget=900e6, forced=(), excluded=(), scenario=CostScenario.MID, rid=None):
        req = PortfolioRequest(snapshot_id="eval", budget_usd=budget, weights=dict(DEFAULT_WEIGHTS),
                               cost_scenario=scenario, forced=list(forced), excluded=list(excluded))
        needs = build_needs(options, req.weights, SYSTEM_GROUPS)
        t0 = time.perf_counter()
        res, _ = solve_portfolio(options, req, needs, self.planning, result_id=rid)
        secs = time.perf_counter() - t0
        return res, check_portfolio(res, options, needs, self.planning), secs


_DATA: list[_Data] = []


def _data() -> _Data:
    if not _DATA:
        _DATA.append(_Data())
    return _DATA[0]


def _reset_data_cache() -> None:
    _DATA.clear()


def _override(building_id: str, system: str, condition: int, status=ReviewStatus.ACCEPTED, oid="eval-ovr") -> OverrideProposal:
    return OverrideProposal(
        id=oid, building_id=building_id, system=system, field="condition", proposed_condition=condition,
        proposed_cost_line=CostLine.REPLACEMENT, evidence_ids=["eval"], reason="evaluation input (in memory, not persisted)",
        uncertainty="evaluation only", status=status,
    )


# ----------------------------------------------------------------------------- solver suites


def _synthetic(rng: random.Random, n_buildings: int) -> list[InvestmentOption]:
    from app.contracts import SystemLine

    systems = sorted(SYSTEM_GROUPS)
    out: list[InvestmentOption] = []
    for b in range(n_buildings):
        bid = f"SYN-{b:02d}"
        lines, total = [], 0.0
        for s in systems:
            cond = rng.choices([1, 2, 3, 4, 5], [1, 7, 5, 4, 2])[0]
            cost = float(rng.randrange(0, 4_000_000, 1000))
            total += cost
            lines.append(SystemLine(system=s, condition=cond, in_scope=cond >= 4, cost_line=CostLine.REPAIR, cost_usd=cost))
        out.append(InvestmentOption(building_id=bid, option=OptionKind.REPAIR, scope_systems=[l.system for l in lines if l.in_scope],
                                    lines=lines, cost_low=total * 0.9, cost_mid=total * 1.125, cost_high=total * 1.35,
                                    cost_basis="synthetic", coverage_assumption="4-5"))
        base = rng.uniform(5e6, 60e6)
        for kind, mult, cov in [(OptionKind.RENOVATE, 1.0, 3), (OptionKind.ADD_RENOVATE, 1.5, 1), (OptionKind.REPLACE, 1.9, 1)]:
            prov = rng.random() < 0.15
            lo, hi = base * mult, base * mult * 1.35
            out.append(InvestmentOption(building_id=bid, option=kind, scope_systems=[l.system for l in lines if l.condition >= cov],
                                        cost_low=None if prov else lo, cost_mid=None if prov else (lo + hi) / 2,
                                        cost_high=None if prov else hi, cost_basis="synthetic", coverage_assumption=f"{cov}-5",
                                        provisional=prov))
    return out


def _brute_force_agreement(n: int, seed: int = 20261205):
    rng = random.Random(seed)
    failures, t_milp, t_bf, feasible = [], [], [], 0
    for t in range(n):
        nb = rng.randint(2, 5)
        opts = _synthetic(rng, nb)
        req = PortfolioRequest(
            snapshot_id="eval-synthetic", budget_usd=rng.uniform(5e6, 150e6), cost_scenario=rng.choice(list(CostScenario)),
            msba_rate=rng.choice([0.0, 0.0, 0.55]),
            weights={"severity": rng.uniform(0, 2), "life_safety": rng.uniform(0, 3), "hvac": rng.uniform(0, 2)},
        )
        if rng.random() < 0.3:
            o = rng.choice([o for o in opts if not o.provisional])
            req = req.model_copy(update={"forced": [(o.building_id, o.option)]})
        needs = build_needs(opts, req.weights)
        t0 = time.perf_counter()
        res, _ = solve_portfolio(opts, req, needs)
        t_milp.append(time.perf_counter() - t0)
        t0 = time.perf_counter()
        bf = brute_force(opts, req, needs)
        t_bf.append(time.perf_counter() - t0)
        chk = check_portfolio(res, opts, needs)
        if not chk.ok:
            failures.append({"instance": t, "checker": chk.violations})
            continue
        if bf is None:
            if res.solver_status != SolverStatus.INFEASIBLE:
                failures.append({"instance": t, "brute": "infeasible", "milp": res.solver_status.value})
            continue
        feasible += 1
        if res.solver_status != SolverStatus.OPTIMAL or abs(res.benefit - bf[0]) > 1e-6 * max(1.0, bf[0]):
            failures.append({"instance": t, "milp_benefit": res.benefit, "brute_benefit": bf[0], "status": res.solver_status.value})
        elif abs(res.spend_usd - bf[1]) > 1.0:
            failures.append({"instance": t, "tie_break_spend": [res.spend_usd, bf[1]]})
    sample = {"instances": n, "feasible": feasible, "infeasible": n - feasible, "buildings_per_instance": "2-5",
              "seed": seed, "milp_mean_ms": round(1000 * sum(t_milp) / n, 2), "brute_mean_ms": round(1000 * sum(t_bf) / n, 2)}
    return n - len(failures), n, failures, sample, "synthetic instances; brute force enumerates every assignment"


def _checker_real_data(budgets: list[float]):
    d = _data()
    tb = EXPECTED["techboston"]["building_id"]
    runs = [("raw", d.raw, b) for b in budgets]
    runs.append(("corrected: TechBoston boiler override", d.options([_override(tb, BOILER, 5)]), 900e6))
    failures, sample_runs = [], []
    for label, opts, budget in runs:
        res, chk, secs = d.solve(opts, budget)
        mand = sum(1 for n in build_needs(opts, DEFAULT_WEIGHTS, SYSTEM_GROUPS).needs if n.mandatory and n.building_id in d.planning)
        sample_runs.append({"plan": label, "budget_usd": budget, "status": res.solver_status.value, "funded": len(res.selected),
                            "spend_usd": round(res.spend_usd), "needs_covered": res.needs_covered,
                            "mandatory_needs": mand, "checks_run": chk.checks_run, "ms": round(secs * 1000, 1)})
        if res.solver_status != SolverStatus.OPTIMAL:
            failures.append({"plan": label, "budget_usd": budget, "status": res.solver_status.value, "reason": res.infeasible_reason})
        elif not chk.ok:
            failures.append({"plan": label, "budget_usd": budget, "violations": chk.violations})
    n = len(runs)
    return (n - len(failures), n, failures,
            {"plans": sample_runs, "buildings": len(d.planning), "checks_per_plan": "budget, one option/building, provisional, "
             "forced/excluded, mandatory coverage, cost/benefit/scope recomputation, totals"},
            "real data (111 occupied schools); a plan passes when optimal and every independent check holds")


def _timing_real_data(repeats: int, limit_s: float = 10.0):
    d = _data()
    times, failures = [], []
    for i in range(repeats):
        res, chk, secs = d.solve(d.raw, 900e6)
        times.append(secs)
        if secs > limit_s or res.solver_status != SolverStatus.OPTIMAL:
            failures.append({"run": i, "seconds": round(secs, 3), "status": res.solver_status.value})
    n_vars = sum(1 for o in d.raw if not o.provisional)
    return (repeats - len(failures), repeats, failures,
            {"runs": repeats, "median_s": round(median(times), 3), "max_s": round(max(times), 3), "limit_s": limit_s,
             "variables": n_vars, "buildings": len(d.planning)},
            "wall-clock of solve_portfolio (two-stage: max benefit, then least spend) at $900M on the raw snapshot")


def _infeasibility_reported():
    d = _data()
    big = max((o for o in d.raw if o.option == OptionKind.REPLACE and not o.provisional and o.cost_mid), key=lambda o: o.cost_mid)
    cases = [
        ("budget below mandatory needs", dict(budget=1_000_000.0)),
        ("forced item over budget", dict(budget=big.cost_mid - 1, forced=[(big.building_id, big.option)])),
        ("forced and excluded", dict(forced=[(big.building_id, big.option)], excluded=[(big.building_id, big.option)])),
        ("two options forced for one building", dict(forced=[(big.building_id, OptionKind.REPAIR), (big.building_id, OptionKind.REPLACE)])),
    ]
    failures, sample = [], []
    for label, kw in cases:
        res, chk, _ = d.solve(d.raw, **kw)
        ok = res.solver_status == SolverStatus.INFEASIBLE and not res.selected and bool(res.infeasible_reason) and chk.ok
        sample.append({"case": label, "status": res.solver_status.value, "reason": res.infeasible_reason})
        if not ok:
            failures.append({"case": label, "status": res.solver_status.value, "selected": len(res.selected), "reason": res.infeasible_reason})
    return len(cases) - len(failures), len(cases), failures, {"cases": sample}, "infeasible requests must return no plan and name the conflict; constraints are never relaxed"


def _tamper_detection():
    d = _data()
    res, chk, _ = d.solve(d.raw, 900e6)
    if not chk.ok or not res.selected:
        return 0, 1, ["base plan not checker-clean"], {}, None
    opts, needs = d.raw, build_needs(d.raw, DEFAULT_WEIGHTS, SYSTEM_GROUPS)
    s0 = res.selected[0]
    mand_b = next((n.building_id for n in needs.needs if n.mandatory), None)
    tampered = {
        "over budget": res.model_copy(update={"request": res.request.model_copy(update={"budget_usd": res.spend_usd - 10})}),
        "two options for one building": res.model_copy(update={"selected": res.selected + [s0.model_copy(update={"option": OptionKind.REPLACE})]}),
        "understated cost": res.model_copy(update={"selected": [s0.model_copy(update={"cost_usd": s0.cost_usd / 2})] + res.selected[1:]}),
        "inflated benefit": res.model_copy(update={"benefit": res.benefit + 1}),
        "scope claims an uncovered system": res.model_copy(update={"selected": [s0.model_copy(update={"scope_systems": s0.scope_systems + ["Lighting"]})] + res.selected[1:]}),
        "mandatory need dropped": res.model_copy(update={"selected": [s for s in res.selected if s.building_id != mand_b]}),
        "wrong deferred list": res.model_copy(update={"deferred_building_ids": res.deferred_building_ids[1:]}),
    }
    failures = [k for k, r in tampered.items() if check_portfolio(r, opts, needs, d.planning).ok]
    return len(tampered) - len(failures), len(tampered), [f"checker missed: {k}" for k in failures], {"tampered_results": list(tampered)}, \
        "each tampered copy of a real $900M plan must be rejected by the independent checker"


def solver_suites(quick: bool = False) -> list[Suite]:
    _reset_data_cache()
    return [
        _suite("solver.brute_force_agreement", lambda: _brute_force_agreement(30 if quick else 100)),
        _suite("solver.checker_real_data", lambda: _checker_real_data([900e6, 400e6] if quick else [900e6, 600e6, 400e6, 200e6])),
        _suite("solver.timing_real_data", lambda: _timing_real_data(1 if quick else 3)),
        _suite("solver.infeasibility_reported", _infeasibility_reported),
        _suite("solver.checker_tamper_detection", _tamper_detection),
    ]


# ----------------------------------------------------------------------------- case suites


def _quincy():
    e = EXPECTED["quincy"]
    p = _data().by_id.get(e["building_id"])
    if p is None:
        return 0, 1, [f"{e['building_id']} not in the planning set"], {}, None
    cond = {s.system: s.condition for s in p.systems}
    failures = [f"{sys}: rated {cond.get(sys)}, expected {want}" for sys, want in e["conditions"].items() if cond.get(sys) != want]
    normal = sum(t.count for t in p.ticket_signals if BOILER_NORMAL.search(t.pattern))
    if normal != e["boiler_normal_tickets"]:
        failures.append(f"'boiler running normally' tickets: {normal}, expected {e['boiler_normal_tickets']}")
    lockout = [(t.pattern, t.count, t.emergency_count) for t in p.ticket_signals if re.search("lockout", t.pattern, re.I)]
    total = len(e["conditions"]) + 1
    return total - len(failures), total, failures, {
        "building_id": p.building_id, "conditions": {k: cond.get(k) for k in e["conditions"]},
        "boiler_running_normally_tickets": normal,
        "context_lockout_tickets": [{"pattern": a, "count": b, "emergency": c} for a, b, c in lockout],
    }, ("evidence points to controls (5) and heating distribution (4), boiler rated 2; lockout tickets are "
        "reported as context, the eval does not claim the boiler has no issues")


def _techboston(variants: list[tuple[str, int, ReviewStatus]], note: str):
    d, e = _data(), EXPECTED["techboston"]
    bid = e["building_id"]
    from app.optimizer.compare import compare_portfolios

    p = d.by_id[bid]
    boiler = next(s for s in p.systems if s.system == BOILER)
    fails = sum(t.count for t in p.ticket_signals if BOILER_FAILURE.search(t.pattern))
    failures, checks = [], 0

    def check(ok: bool, msg: str) -> None:
        nonlocal checks
        checks += 1
        if not ok:
            failures.append(msg)

    check(boiler.condition == e["boiler_condition"], f"boiler rated {boiler.condition}, expected {e['boiler_condition']}")
    check(fails == e["failure_tickets"], f"boiler-failure tickets {fails}, expected {e['failure_tickets']}")
    raw_res, raw_chk, _ = d.solve(d.raw, e["budget_usd"], rid="eval-raw")
    check(raw_chk.ok and raw_res.solver_status == SolverStatus.OPTIMAL, f"raw plan: {raw_res.solver_status.value} {raw_chk.summary()}")
    raw_tb = next((s.option.value for s in raw_res.selected if s.building_id == bid), "deferred")
    out = {}
    for label, cond, status in variants:
        ovr = _override(bid, BOILER, cond, status, oid=f"eval-ovr-{cond}-{status.value}")
        opts = d.build_options(d.profiles, d.cost_rows, [ovr])
        res, chk, _ = d.solve(opts, e["budget_usd"], rid=f"eval-alt-{cond}-{status.value}")
        check(chk.ok and res.solver_status == SolverStatus.OPTIMAL, f"{label}: {res.solver_status.value} {chk.summary()}")
        cmp = compare_portfolios(raw_res, res, d.raw, opts, [], [ovr], record=False)
        sc = cmp.scope_changes
        alt_tb = next((s.option.value for s in res.selected if s.building_id == bid), "deferred")
        switched = sorted({s.building_id for s in cmp.added} & {s.building_id for s in cmp.removed})
        out[label] = {
            "techboston_raw_plan": raw_tb, "techboston_corrected_plan": alt_tb,
            "scope_changes": [{"building_id": c.building_id, "system": c.system, "included": [c.included_before, c.included_after],
                               "line_delta_usd": c.delta_line_usd, "mid_plan_cost_delta_usd": c.delta_mid_usd,
                               "override_id": c.override_id} for c in sc],
            "option_switches_elsewhere": [b for b in switched if b != bid],
            "added_only": sorted({s.building_id for s in cmp.added} - set(switched)),
            "removed_only": sorted({s.building_id for s in cmp.removed} - set(switched)),
        }
        if status == ReviewStatus.REJECTED:
            check(not sc and not cmp.added and not cmp.removed, f"{label}: expected no change, got {len(sc)} scope change(s)")
            continue
        check(alt_tb == raw_tb, f"{label}: TechBoston {raw_tb} in the raw plan but {alt_tb} in the corrected plan")
        check(len(sc) == 1, f"{label}: {len(sc)} scope changes, expected exactly 1")
        if len(sc) == 1:
            c = sc[0]
            check(c.building_id == bid and c.system == BOILER, f"{label}: change at {c.building_id}/{c.system}")
            check(not c.included_before and c.included_after, f"{label}: included {c.included_before}->{c.included_after}")
            check(c.delta_line_usd == e["line_delta_usd"], f"{label}: line delta {c.delta_line_usd}, expected {e['line_delta_usd']}")
            check(abs(c.delta_mid_usd - e["line_delta_usd"] * COST_RANGE[CostScenario.MID]) < 0.5,
                  f"{label}: mid delta {c.delta_mid_usd}, expected line x 1.125")
            check(c.override_id == ovr.id, f"{label}: override_id {c.override_id}")
    return checks - len(failures), checks, failures, {
        "building_id": bid, "boiler_condition": boiler.condition, "boiler_failure_tickets": fails, "budget_usd": e["budget_usd"],
        "weights": dict(DEFAULT_WEIGHTS), "variants": out,
        "labels": "line_delta_usd = REPLACEMENT_COST_USD - REPAIR_COST_USD (unmultiplied); mid_plan_cost_delta_usd = line x 1.125",
    }, note


def _bla():
    e = EXPECTED["bla"]
    bid = e["building_id"]
    try:
        from app.extraction.evidence import compare_to_table
    except ImportError as ex:
        raise _Skip(f"extraction module not available: {ex}") from ex
    d = _data()
    s = compare_to_table(bid)
    roof = {x.field: x for x in s.discrepancies if x.system == ROOF}
    failures, checks = [], 0
    for field, key in (("condition", "condition"), ("installed", "installed")):
        checks += 1
        x = roof.get(field)
        if x is None or x.table_value != e["table"][key] or x.pdf_value_mapped != e["pdf"][key]:
            failures.append(f"roof {field}: got {None if x is None else (x.table_value, x.pdf_value_mapped)}, "
                            f"expected table {e['table'][key]} vs PDF {e['pdf'][key]}")
    # Not picked: with no accepted override, planning keeps the table's value (both sources stay on record).
    checks += 1
    rep = next(o for o in d.raw if o.building_id == bid and o.option == OptionKind.REPAIR)
    line = next((l for l in rep.lines if l.system == ROOF), None)
    if line is None or str(line.condition) != e["table"]["condition"] or line.override_id is not None:
        failures.append(f"planning roof line changed without review: {line}")
    # Escalation by the deterministic conflict finder, when lane 1 has merged it.
    escalation = "not checked: app.evidence.find_conflicts not merged"
    try:
        from app.evidence import find_conflicts  # type: ignore[attr-defined]
    except ImportError:
        find_conflicts = None
    if find_conflicts is not None:
        checks += 1
        props = [p for p in find_conflicts(bid) if p.system == ROOF]
        escalation = [p.status.value for p in props]
        if not props or any(p.status != ReviewStatus.ESCALATED for p in props):
            failures.append(f"roof conflict status {escalation}, expected escalated")
    first = next(iter(roof.values()), None)
    return checks - len(failures), checks, failures, {
        "building_id": bid, "source_id": first.source_id if first else None, "page": first.page if first else None,
        "discrepancies": {k: [v.table_value, v.pdf_value_mapped] for k, v in roof.items()},
        "planning_roof_condition": line.condition if line else None, "escalation": escalation,
    }, "both sources kept; planning keeps the table value until a person resolves the conflict"


def _capacity_counterfactual():
    d = _data()
    from app.optimizer.compare import compare_portfolios

    failures, checks, sample = [], 0, {}
    for bid, (enr, cap) in EXPECTED["capacity"].items():
        checks += 1
        p = d.by_id.get(bid)
        got = (p.enrollment_sy2026, p.design_capacity) if p else None
        sample[bid] = {"enrollment": got[0] if got else None, "capacity": got[1] if got else None,
                       "utilization": p.utilization if p else None}
        if got != (enr, cap):
            failures.append(f"{bid}: enrollment/capacity {got}, expected {(enr, cap)}")
    base, base_chk, _ = d.solve(d.raw, 900e6, rid="eval-cf-base")
    funded = {s.building_id: s.option.value for s in base.selected}
    runs = []
    for bid, kind in (("BPS-101", OptionKind.ADD_RENOVATE), ("BPS-058", OptionKind.REPLACE)):
        opt = next((o for o in d.raw if o.building_id == bid and o.option == kind), None)
        if opt is None or opt.provisional:
            checks += 1
            failures.append(f"{bid} {kind.value}: no costed option to force")
            continue
        res, chk, _ = d.solve(d.raw, 900e6, forced=[(bid, kind)], rid=f"eval-cf-{bid}")
        checks += 1
        if res.solver_status in (SolverStatus.INFEASIBLE, SolverStatus.ERROR):
            ok = bool(res.infeasible_reason) and not res.selected
            runs.append({"forced": [bid, kind.value], "status": res.solver_status.value, "reason": res.infeasible_reason})
            if not ok:
                failures.append(f"{bid}: infeasible without a reason")
            continue
        chosen = {s.building_id: s.option for s in res.selected}
        if chosen.get(bid) != kind or not chk.ok:
            failures.append(f"{bid} {kind.value}: forced item missing or checker failed ({chk.summary()})")
        cmp = compare_portfolios(base, res, d.raw, d.raw, [], [], record=False)
        # independent recomputation of the diff
        b_sel = {(s.building_id, s.option) for s in base.selected}
        a_sel = {(s.building_id, s.option) for s in res.selected}
        checks += 1
        if {(s.building_id, s.option) for s in cmp.added} != a_sel - b_sel or {(s.building_id, s.option) for s in cmp.removed} != b_sel - a_sel \
                or abs(cmp.cost_delta_usd - (res.spend_usd - base.spend_usd)) > 1.0:
            failures.append(f"{bid}: comparison diff does not match independent recomputation")
        runs.append({"forced": [bid, kind.value], "status": res.solver_status.value, "cost_usd": round(opt.cost_mid),
                     "displaced": sorted(b for b, _ in b_sel - a_sel if b not in {x for x, _ in a_sel}),
                     "option_switches": sorted(b for b, _ in b_sel - a_sel if b in {x for x, _ in a_sel}),
                     "benefit_delta": round(res.benefit - base.benefit, 3), "spend_delta_usd": round(res.spend_usd - base.spend_usd)})
    sample.update({"base_plan_900M": {"BPS-101": funded.get("BPS-101", "deferred"), "BPS-058": funded.get("BPS-058", "deferred"),
                                      "checker": base_chk.summary()}, "counterfactuals": runs})
    return checks - len(failures), checks, failures, sample, \
        "shows the trade-off of forcing each school in; consolidation is left to the committee (no closure inferred)"


def case_suites(quick: bool = False) -> list[Suite]:
    _reset_data_cache()
    return [
        _suite("case.quincy_public_answer", _quincy),
        _suite("case.techboston_scope_change", lambda: _techboston(
            [("accepted, rated 5 (documented override)", 5, ReviewStatus.ACCEPTED), ("rejected", 5, ReviewStatus.REJECTED)],
            "SPEC acceptance: documented override (Good -> Critical, replacement line) gives exactly one scope change; rejected gives none")),
        _suite("case.techboston_agent_shape", lambda: _techboston(
            [("accepted, rated 4 (live agent proposal shape)", 4, ReviewStatus.ACCEPTED)],
            "sensitivity: the live agent proposes condition 4 + replacement line; checks TechBoston stays funded with the boiler in scope")),
        _suite("case.bla_roof_escalation", _bla),
        _suite("case.obryant_community_counterfactual", _capacity_counterfactual),
    ]
