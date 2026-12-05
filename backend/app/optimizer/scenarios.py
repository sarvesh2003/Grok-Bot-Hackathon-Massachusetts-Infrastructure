"""Compare-by-id and counterfactual services (P2-B).

Portfolios come from P2-A's portfolio_service (run_portfolio / get_run); each run
keeps the exact options it was solved on, and comparisons use those. Overrides come
through sources. Nothing here relaxes a constraint: an infeasible counterfactual is
returned as infeasible, with the solver's reason, and no comparison.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from app.contracts import OptionKind, PortfolioResult, ScenarioComparison, SolverStatus
from app.optimizer import sources
from app.optimizer.compare import compare_portfolios


class CounterfactualResponse(BaseModel):
    result: PortfolioResult
    comparison: Optional[ScenarioComparison] = None  # None when the forced plan is infeasible
    note: Optional[str] = None


class CheckFailed(RuntimeError):
    """The independent checker rejected a result: never present it."""


def _portfolio_service():
    from app.optimizer import portfolio_service  # P2-A

    return portfolio_service


def _run(pid: str):
    run = _portfolio_service().get_run(pid)
    if run is None:
        raise KeyError(pid)
    return run


def compare_by_id(base_id: str, alt_id: str) -> ScenarioComparison:
    base, alt = _run(base_id), _run(alt_id)
    bs, as_ = base.result.request.snapshot_id, alt.result.request.snapshot_id
    base_ovr = sources.snapshot_overrides(bs)
    alt_ovr = base_ovr if as_ == bs else sources.snapshot_overrides(as_)
    return compare_portfolios(base.result, alt.result, base.options, alt.options, base_ovr, alt_ovr)


def validate_forced(forced: list[tuple[str, OptionKind]], options) -> None:
    """Forced items must name a planning building and a non-provisional option.
    Raises ValueError with the reason (the API turns it into a 400)."""
    if not forced:
        raise ValueError("forced must name at least one (building_id, option)")
    opts = {(o.building_id, o.option): o for o in options}
    bids = {b for b, _ in opts}
    seen: set[str] = set()
    for bid, kind in forced:
        if bid not in bids:
            raise ValueError(f"{bid} is not an occupied school in the planning set")
        if bid in seen:
            raise ValueError(f"{bid} is forced twice; at most one option per building")
        seen.add(bid)
        o = opts.get((bid, kind))
        if o is None or o.provisional:
            raise ValueError(f"{bid} / {kind.value} has no cost in the data (provisional); staff must supply one")


def counterfactual(portfolio_id: str, forced: list[tuple[str, OptionKind]]) -> CounterfactualResponse:
    ps = _portfolio_service()
    base = _run(portfolio_id)
    validate_forced(forced, base.options)
    new_bids = {b for b, _ in forced}
    keep = [f for f in base.result.request.forced if f[0] not in new_bids]
    req = base.result.request.model_copy(update={"forced": keep + list(forced)})
    run = ps.run_portfolio(req, options=base.options, planning_building_ids=base.planning_building_ids)
    result = run.result
    if result.solver_status in (SolverStatus.INFEASIBLE, SolverStatus.ERROR):
        return CounterfactualResponse(
            result=result,
            comparison=None,
            note=f"No plan meets every constraint with {', '.join(f'{b} {k.value}' for b, k in forced)} forced in: "
            + (result.infeasible_reason or "solver gave no reason"),
        )
    if not run.check.ok:
        raise CheckFailed("independent portfolio check failed: " + run.check.summary())
    ovr = sources.snapshot_overrides(req.snapshot_id)
    return CounterfactualResponse(
        result=result, comparison=compare_portfolios(base.result, result, base.options, run.options, ovr, ovr)
    )
