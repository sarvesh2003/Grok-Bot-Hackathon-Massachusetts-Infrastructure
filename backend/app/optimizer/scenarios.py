"""Compare-by-id and counterfactual services (P2-B).

Portfolios come from P2-A's portfolio_service (get_portfolio / run_portfolio);
options and overrides come through options.get_options / sources. Nothing here
relaxes a constraint: an infeasible counterfactual is returned as infeasible,
with the solver's reason, and no comparison.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from app.contracts import OptionKind, PortfolioResult, ScenarioComparison, SolverStatus
from app.optimizer import sources
from app.optimizer.compare import compare_portfolios
from app.optimizer.options import get_options


class CounterfactualResponse(BaseModel):
    result: PortfolioResult
    comparison: Optional[ScenarioComparison] = None  # None when the forced plan is infeasible
    note: Optional[str] = None


def _portfolio_service():
    try:
        from app.optimizer import portfolio_service  # P2-A
    except ImportError as e:
        raise sources.DataUnavailable(f"portfolio service (P2-A) not available: {e}") from e
    return portfolio_service


def compare_by_id(base_id: str, alt_id: str) -> ScenarioComparison:
    ps = _portfolio_service()
    base, alt = ps.get_portfolio(base_id), ps.get_portfolio(alt_id)
    bs, as_ = base.request.snapshot_id, alt.request.snapshot_id
    base_opts = get_options(bs)
    alt_opts = base_opts if as_ == bs else get_options(as_)
    base_ovr = sources.snapshot_overrides(bs)
    alt_ovr = base_ovr if as_ == bs else sources.snapshot_overrides(as_)
    return compare_portfolios(base, alt, base_opts, alt_opts, base_ovr, alt_ovr)


def validate_forced(forced: list[tuple[str, OptionKind]], snapshot_id: str) -> None:
    """Forced items must name a planning building and a non-provisional option.
    Raises ValueError with the reason (the API turns it into a 400)."""
    if not forced:
        raise ValueError("forced must name at least one (building_id, option)")
    opts = {(o.building_id, o.option): o for o in get_options(snapshot_id)}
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
    base = ps.get_portfolio(portfolio_id)
    snap = base.request.snapshot_id
    validate_forced(forced, snap)
    new_bids = {b for b, _ in forced}
    keep = [f for f in base.request.forced if f[0] not in new_bids]
    req = base.request.model_copy(update={"forced": keep + list(forced)})
    result = ps.run_portfolio(req)
    if result.solver_status in (SolverStatus.INFEASIBLE, SolverStatus.ERROR):
        return CounterfactualResponse(
            result=result,
            comparison=None,
            note=f"No plan meets every constraint with {', '.join(f'{b} {k.value}' for b, k in forced)} forced in: "
            + (result.infeasible_reason or "solver gave no reason"),
        )
    opts = get_options(snap)
    ovr = sources.snapshot_overrides(snap)
    return CounterfactualResponse(result=result, comparison=compare_portfolios(base, result, opts, opts, ovr, ovr))
