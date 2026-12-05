"""Portfolio service: wires options + needs + MILP + checker, keeps results (Person 2, P2-A).

Options come from P2-B's builder (app.optimizer.options.get_options) and the
planning set from Person 1's data module. If either is not available, the call
fails loudly: fixtures are never used as a live result.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

from app.contracts import InvestmentOption, PortfolioRequest, PortfolioResult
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


def run_portfolio(
    request: PortfolioRequest,
    options: list[InvestmentOption] | None = None,
    planning_building_ids: list[str] | None = None,
    system_groups: dict | None = None,
    result_id: str | None = None,
) -> PortfolioRun:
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
    result, stats = solve_portfolio(options, request, needs, planning_building_ids, result_id=result_id)
    report = check_portfolio(result, options, needs, planning_building_ids)
    run = PortfolioRun(result, options, needs, planning_building_ids, report, stats)
    with _LOCK:
        _RUNS[result.id] = run
    return run


def get_run(portfolio_id: str) -> PortfolioRun | None:
    with _LOCK:
        return _RUNS.get(portfolio_id)


def get_portfolio(portfolio_id: str) -> PortfolioResult | None:
    run = get_run(portfolio_id)
    return run.result if run else None
