"""Portfolio service: wires options + needs + MILP + checker, keeps results (Person 2, P2-A).

Options come from P2-B's builder (app.optimizer.options.get_options) and the
planning set from Person 1's data module. If either is not available, the call
fails loudly: fixtures are never used as a live result.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Any

from app.contracts import CalculationRecord, InvestmentOption, Label, OptionKind, PortfolioRequest, PortfolioResult
from app.optimizer.checker import CheckReport, check_portfolio
from app.optimizer.milp import SolveStats, solve_portfolio
from app.optimizer.needs import NeedSet, build_needs, validate_weights


class ServiceUnavailable(RuntimeError):
    """A dependency (options builder, data module) is not merged or failed."""


@dataclass
class PortfolioRun:
    result: PortfolioResult
    options: list[InvestmentOption]
    needs: NeedSet
    planning_building_ids: list[str]
    check: CheckReport
    stats: SolveStats
    #: set only when the run was made with exclude_funded=True (opt-in); None otherwise
    funded_exclusions: dict[str, Any] | None = field(default=None)


_RUNS: dict[str, PortfolioRun] = {}
_LOCK = threading.Lock()


def _load_options(snapshot_id: str) -> list[InvestmentOption]:
    try:
        from app.optimizer.options import get_options  # P2-B
    except ImportError as e:
        raise ServiceUnavailable("options builder (app.optimizer.options) is not merged yet") from e
    return get_options(snapshot_id)


def _planning_ids(options: list[InvestmentOption]) -> list[str]:
    """The 111 occupied schools from Person 1's data module.

    Falls back to the options' own building set (the options builder already restricts
    to occupied schools) when the data module is absent or its database is unavailable,
    or when its ids do not overlap the options at all (e.g. synthetic test options).
    """
    option_ids = sorted({o.building_id for o in options})
    try:
        from app.data import planning_building_ids  # Person 1
    except ImportError:
        return option_ids
    try:
        ids = list(planning_building_ids())
    except RuntimeError:  # app.data.DataUnavailableError
        return option_ids
    if not set(ids) & set(option_ids):
        return option_ids
    return ids


def _system_groups() -> dict[str, str] | None:
    try:
        from app.data import system_groups  # Person 1 (optional)
    except ImportError:
        return None
    try:
        return system_groups()
    except RuntimeError:  # database unavailable: needs.SYSTEM_GROUPS (same published taxonomy) applies
        return None


# ----------------------------------------------------------------------------- opt-in: work already funded

#: Options treated as "already funded" at a building with a matched FY27 commitment.
FUNDED_EXCLUDED_OPTIONS: tuple[OptionKind, ...] = (OptionKind.RENOVATE, OptionKind.ADD_RENOVATE, OptionKind.REPLACE)
FUNDED_RULE = (
    "ASSUMPTION (opt-in exclude_funded, off by default): at a planning school with a FY27 capital-plan commitment "
    "matched to it by Person 1's data module (building_ids non-empty: coordinates or coordinates+name), the "
    "renovate, addition/renovation and replace options are excluded as already funded; repair stays available so "
    "urgent and mandatory needs can still be met. Ambiguous, unmatched and district-wide rows are ignored. "
    "No commitment budget is used, so program-total budgets are never summed per building."
)


def funded_calc_id(portfolio_id: str) -> str:
    return f"calc-funded-exclusions-{portfolio_id}"


def _funded_exclusions(planning_building_ids: list[str], forced: set[tuple[str, OptionKind]]) -> dict[str, Any]:
    try:
        from app.data import list_commitments  # Person 1
    except ImportError as e:
        raise ServiceUnavailable("exclude_funded needs app.data.list_commitments (not available)") from e
    try:
        rows = list(list_commitments())
    except RuntimeError as e:  # DataUnavailableError
        raise ServiceUnavailable(f"exclude_funded: commitments unavailable: {e}") from e
    plan = set(planning_building_ids)
    by_b: dict[str, list[dict]] = {}
    ignored_ambiguous = []
    for r in rows:
        if not r["building_ids"]:
            if r.get("candidate_building_ids") and set(r["candidate_building_ids"]) & plan:
                ignored_ambiguous.append(r["id"])
            continue
        for b in r["building_ids"]:
            if b in plan:
                by_b.setdefault(b, []).append({
                    "id": r["id"], "project_title": r["project_title"], "project_number": r.get("project_number"),
                    "publish_status": r.get("publish_status"), "match_method": r["match_method"],
                    "budget_is_program_total": r["budget_is_program_total"],
                })
    pairs = [(b, k) for b in sorted(by_b) for k in FUNDED_EXCLUDED_OPTIONS if (b, k) not in forced]
    kept_forced = sorted(f"{b} {k.value}" for b in by_b for k in FUNDED_EXCLUDED_OPTIONS if (b, k) in forced)
    return {"pairs": pairs, "buildings": by_b, "kept_forced": kept_forced, "ignored_ambiguous": sorted(ignored_ambiguous)}


def _funded_record(pid: str, request: PortfolioRequest, funded: dict[str, Any], verified: bool) -> CalculationRecord:
    assumptions = [FUNDED_RULE]
    if funded["kept_forced"]:
        assumptions.append("forced by the request, so not excluded: " + ", ".join(funded["kept_forced"]))
    if funded["ignored_ambiguous"]:
        assumptions.append("ambiguous commitment rows ignored (no building match): " + ", ".join(funded["ignored_ambiguous"]))
    return CalculationRecord(
        id=funded_calc_id(pid), value=float(len(funded["pairs"])), unit="options excluded as already funded",
        formula="for each planning school with a matched FY27 commitment: exclude renovate, add_renovate, replace",
        inputs={b: float(len(v)) for b, v in funded["buildings"].items()},
        source_ids=sorted({c["id"] for v in funded["buildings"].values() for c in v}),
        assumptions=assumptions, snapshot_id=request.snapshot_id, label=Label.DERIVED, verified=verified,
    )


def run_portfolio(
    request: PortfolioRequest,
    options: list[InvestmentOption] | None = None,
    planning_building_ids: list[str] | None = None,
    system_groups: dict | None = None,
    result_id: str | None = None,
    exclude_funded: bool = False,
) -> PortfolioRun:
    """Solve, check and store a portfolio.

    exclude_funded (opt-in, default False): exclude options already funded in the FY27 capital plan
    (FUNDED_RULE). The pairs are appended to the echoed request.excluded, so counterfactual and stress
    re-runs keep them, and a CalculationRecord (funded_calc_id) in result.calculation_ids labels the run.
    With the flag off nothing below changes.
    """
    errs = validate_weights(request.weights)
    if errs:
        raise ValueError("; ".join(errs))
    if request.budget_usd < 0:
        raise ValueError("budget_usd must be >= 0")
    if not 0 <= request.msba_rate < 1:
        raise ValueError("msba_rate must be in [0, 1)")
    if options is None:
        options = _load_options(request.snapshot_id)
    if planning_building_ids is None:
        planning_building_ids = _planning_ids(options)
    groups = system_groups if system_groups is not None else _system_groups()
    needs = build_needs(options, request.weights, groups)
    funded = None
    if exclude_funded:
        forced = {(b, OptionKind(k)) for b, k in request.forced}
        funded = _funded_exclusions(planning_building_ids, forced)
        have = {(b, OptionKind(k)) for b, k in request.excluded}
        request = request.model_copy(update={"excluded": list(request.excluded) + [p for p in funded["pairs"] if p not in have]})
        result_id = result_id or f"pf-{uuid.uuid4().hex[:10]}"
    result, stats = solve_portfolio(options, request, needs, planning_building_ids, result_id=result_id)
    report = check_portfolio(result, options, needs, planning_building_ids)
    if funded is not None:
        rec = _funded_record(result.id, request, funded, verified=report.ok)
        try:
            from app.optimizer.calculations import register  # P2-B's registry behind GET /api/calculations/{id}
            register(rec)
        except ImportError:
            pass
        result = result.model_copy(update={"calculation_ids": list(result.calculation_ids) + [rec.id]})
        funded = {**funded, "pairs": [[b, k.value] for b, k in funded["pairs"]], "record": rec.model_dump(mode="json")}
    run = PortfolioRun(result, options, needs, planning_building_ids, report, stats, funded)
    with _LOCK:
        _RUNS[result.id] = run
    return run


def get_run(portfolio_id: str) -> PortfolioRun | None:
    with _LOCK:
        return _RUNS.get(portfolio_id)


def get_portfolio(portfolio_id: str) -> PortfolioResult | None:
    run = get_run(portfolio_id)
    return run.result if run else None
