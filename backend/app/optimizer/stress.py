"""Stress check (P2-B): is the plan still affordable at high-end costs with no MSBA money?

1. Re-price the ORIGINAL plan's selections under the stress scenario (default: high
   costs, msba_rate 0) and report the shortfall against the same budget.
2. Re-plan with P2-A's solver under the stress scenario (same options, budget,
   weights, forced and excluded items) and compare with the original plan.

Nothing is relaxed: if the forced items no longer fit, the re-plan is reported
infeasible with the solver's reason and no comparison.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from app.contracts import (
    CalculationRecord,
    CostScenario,
    InvestmentOption,
    Label,
    OptionKind,
    PortfolioResult,
    ScenarioComparison,
    SolverStatus,
)
from app.optimizer import calculations, sources
from app.optimizer.compare import compare_portfolios
from app.optimizer.scenarios import CheckFailed, _portfolio_service, _run


class StressResponse(BaseModel):
    result: PortfolioResult                    # re-plan under the stress scenario
    comparison: Optional[ScenarioComparison] = None  # original vs re-plan; None if re-plan infeasible
    shortfall_usd: float                       # max(0, original plan at stress cost - budget); DERIVED
    original_spend_usd: float                  # original plan at its own scenario (as solved)
    original_spend_at_stress_usd: float        # original plan's selections re-priced; DERIVED
    budget_usd: float
    cost_scenario: CostScenario
    msba_rate: float
    calculation_id: str                        # CalculationRecord for shortfall_usd
    label: Label = Label.DERIVED
    note: Optional[str] = None


def stress_cost(option: InvestmentOption, scenario: CostScenario, msba_rate: float) -> Optional[float]:
    """Gross cost at the scenario, less MSBA share on non-repair options (MSBA never funds repair).
    Independent of milp.option_cost on purpose: the two are cross-checked."""
    gross = {CostScenario.LOW: option.cost_low, CostScenario.MID: option.cost_mid, CostScenario.HIGH: option.cost_high}[scenario]
    if gross is None or option.provisional:
        return None
    return gross if option.option == OptionKind.REPAIR else gross * (1.0 - msba_rate)


def stress_calc_id(portfolio_id: str, scenario: CostScenario, msba_rate: float) -> str:
    return f"calc-stress-{portfolio_id}-{scenario.value}-msba{round(msba_rate * 100)}"


def reprice(
    base: PortfolioResult, options: list[InvestmentOption], scenario: CostScenario, msba_rate: float
) -> tuple[float, dict[str, Optional[float]]]:
    """Total stressed cost of the base plan's selections, and the per-selection inputs."""
    idx = {(o.building_id, o.option): o for o in options}
    inputs: dict[str, Optional[float]] = {}
    for s in base.selected:
        o = idx.get((s.building_id, s.option))
        if o is None:
            raise ValueError(f"selected option {s.building_id} / {s.option.value} not in the plan's options")
        c = stress_cost(o, scenario, msba_rate)
        if c is None:
            raise ValueError(f"{s.building_id} / {s.option.value} has no {scenario.value} cost; cannot re-price")
        inputs[f"{s.building_id} {s.option.value}"] = c
    return sum(inputs.values()), inputs  # type: ignore[arg-type]


def _verified(total: float, base: PortfolioResult, options, scenario, msba_rate) -> bool:
    try:
        from app.optimizer.milp import option_cost  # P2-A, cross-check only
    except ImportError:
        return False
    idx = {(o.building_id, o.option): o for o in options}
    other = [option_cost(idx[(s.building_id, s.option)], scenario, msba_rate) for s in base.selected]
    return all(v is not None for v in other) and abs(sum(other) - total) < 1.0  # type: ignore[arg-type]


def stress(portfolio_id: str, cost_scenario: CostScenario = CostScenario.HIGH, msba_rate: float = 0.0) -> StressResponse:
    if not 0 <= msba_rate < 1:
        raise ValueError("msba_rate must be in [0, 1)")
    base_run = _run(portfolio_id)
    base = base_run.result
    req = base.request
    if base.solver_status not in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE):
        raise ValueError(f"portfolio {portfolio_id} is {base.solver_status.value}; there is no plan to stress")
    total, inputs = reprice(base, base_run.options, cost_scenario, msba_rate)
    shortfall = max(0.0, total - req.budget_usd)
    cid = stress_calc_id(portfolio_id, cost_scenario, msba_rate)
    calculations.register(
        CalculationRecord(
            id=cid,
            value=shortfall,
            unit="USD",
            formula=f"max(0, sum(selected option cost at {cost_scenario.value}, less MSBA {msba_rate:.0%} on non-repair) - budget_usd)",
            inputs={**inputs, "budget_usd": req.budget_usd},
            source_ids=[f"portfolio:{portfolio_id}"]
            + sorted({f"simulated_cost_options:{s.building_id}" for s in base.selected}),
            assumptions=[
                f"Cost scenario {cost_scenario.value} (repair x1.35 of line sum; others the organizers' high $/sf)",
                f"MSBA rate {msba_rate:.0%}; MSBA never applies to repair",
                "Same selections as the original plan; nothing re-optimized for this number",
            ],
            snapshot_id=req.snapshot_id,
            label=Label.DERIVED,
            verified=_verified(total, base, base_run.options, cost_scenario, msba_rate),
        )
    )

    stressed_req = req.model_copy(update={"cost_scenario": cost_scenario, "msba_rate": msba_rate})
    run = _portfolio_service().run_portfolio(
        stressed_req, options=base_run.options, planning_building_ids=base_run.planning_building_ids
    )
    common = dict(
        result=run.result,
        shortfall_usd=shortfall,
        original_spend_usd=base.spend_usd,
        original_spend_at_stress_usd=total,
        budget_usd=req.budget_usd,
        cost_scenario=cost_scenario,
        msba_rate=msba_rate,
        calculation_id=cid,
    )
    if run.result.solver_status in (SolverStatus.INFEASIBLE, SolverStatus.ERROR):
        return StressResponse(
            **common,
            comparison=None,
            note="No plan meets every constraint under the stress scenario: "
            + (run.result.infeasible_reason or "solver gave no reason"),
        )
    if not run.check.ok:
        raise CheckFailed("independent portfolio check failed: " + run.check.summary())
    ovr = sources.snapshot_overrides(req.snapshot_id)
    cmp = compare_portfolios(base, run.result, base_run.options, run.options, ovr, ovr)
    return StressResponse(
        **common,
        comparison=cmp,
        note=(
            f"comparison.cost_delta_usd compares the original plan at {req.cost_scenario.value} cost with the "
            f"re-plan at {cost_scenario.value} cost"
        ),
    )
