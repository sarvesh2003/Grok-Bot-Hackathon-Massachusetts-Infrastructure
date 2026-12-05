"""Raw vs corrected (or any two) portfolio comparison with scope_changes[] (P2-B).

added / removed: Selections present in only one plan. A building funded in both
plans with a DIFFERENT option is an option switch: its old Selection is in
removed and its new one in added (same building_id in both lists).
scope_changes: for every building funded in BOTH plans with the SAME option, each
system whose inclusion or cost line changed (SPEC 5E): the change happened inside
the building, which is what the Scope Changed callout shows. delta_line_usd is the unmultiplied
line-item delta; it is 0 when the option is not costed by line (renovate /
add-renovate / replace use a $/sf range, so one system does not move the cost).
"""

from __future__ import annotations

from typing import Iterable, Optional

from app.contracts import (
    COST_RANGE,
    CostLine,
    CostScenario,
    InvestmentOption,
    OptionKind,
    OverrideProposal,
    PortfolioResult,
    ReviewStatus,
    ScenarioComparison,
    ScopeChange,
    SystemLine,
)
from app.optimizer import calculations

OptionIndex = dict[tuple[str, OptionKind], InvestmentOption]


def index_options(options: Iterable[InvestmentOption]) -> OptionIndex:
    return {(o.building_id, o.option): o for o in options}


def _override_ids(overrides: Iterable[OverrideProposal]) -> dict[tuple[str, str], str]:
    return {(o.building_id, o.system): o.id for o in overrides if o.status == ReviewStatus.ACCEPTED}


def _line(opt: InvestmentOption, system: str) -> Optional[SystemLine]:
    return next((l for l in opt.lines if l.system == system), None)


def _systems(opt: InvestmentOption) -> list[str]:
    return [l.system for l in opt.lines] or list(opt.scope_systems)


def building_scope_changes(
    before: InvestmentOption,
    after: InvestmentOption,
    before_overrides: dict[tuple[str, str], str],
    after_overrides: dict[tuple[str, str], str],
) -> list[tuple[ScopeChange, Optional[float], Optional[float]]]:
    """Scope changes for one building funded in both plans, with the raw line costs
    (before, after) kept for the CalculationRecord."""
    bid = before.building_id
    seen: list[str] = []
    for s in _systems(before) + _systems(after) + list(before.scope_systems) + list(after.scope_systems):
        if s not in seen:
            seen.append(s)
    out = []
    for s in sorted(seen):
        lb, la = _line(before, s), _line(after, s)
        inc_b, inc_a = s in before.scope_systems, s in after.scope_systems
        cl_b = lb.cost_line if lb else CostLine.REPAIR
        cl_a = la.cost_line if la else CostLine.REPAIR
        cost_b = lb.cost_usd if lb else None
        cost_a = la.cost_usd if la else None
        cost_moved = lb is not None and la is not None and cost_b != cost_a
        if inc_b == inc_a and cl_b == cl_a and not cost_moved:
            continue
        line_costed = lb is not None and la is not None
        if line_costed and (cost_a is None or cost_b is None):
            raise ValueError(f"missing line cost for {bid} / {s}: a provisional option was selected")
        delta = (cost_a - cost_b) if line_costed else 0.0  # type: ignore[operator]
        oid = (
            (la.override_id if la else None)
            or after_overrides.get((bid, s))
            or (lb.override_id if lb else None)
            or before_overrides.get((bid, s))
        )
        ch = ScopeChange(
            building_id=bid,
            system=s,
            included_before=inc_b,
            included_after=inc_a,
            cost_line_before=cl_b,
            cost_line_after=cl_a,
            delta_line_usd=delta,
            delta_low_usd=delta * COST_RANGE[CostScenario.LOW],
            delta_mid_usd=delta * COST_RANGE[CostScenario.MID],
            delta_high_usd=delta * COST_RANGE[CostScenario.HIGH],
            override_id=oid,
        )
        out.append((ch, cost_b if line_costed else None, cost_a if line_costed else None))
    return out


def compare_portfolios(
    base: PortfolioResult,
    alt: PortfolioResult,
    base_options: Iterable[InvestmentOption],
    alt_options: Iterable[InvestmentOption],
    base_overrides: Iterable[OverrideProposal] = (),
    alt_overrides: Iterable[OverrideProposal] = (),
    record: bool = True,
) -> ScenarioComparison:
    bi, ai = index_options(base_options), index_options(alt_options)
    bo, ao = _override_ids(base_overrides), _override_ids(alt_overrides)
    base_sel = {s.building_id: s for s in base.selected}
    alt_sel = {s.building_id: s for s in alt.selected}
    if len(base_sel) != len(base.selected) or len(alt_sel) != len(alt.selected):
        raise ValueError("a portfolio selects more than one option for a building")

    changes: list[ScopeChange] = []
    switched: list[str] = []
    for bid in sorted(set(base_sel) & set(alt_sel)):
        if base_sel[bid].option != alt_sel[bid].option:
            switched.append(bid)
            continue
        try:
            ob = bi[(bid, base_sel[bid].option)]
            oa = ai[(bid, alt_sel[bid].option)]
        except KeyError as e:
            raise ValueError(f"no option {e.args[0]} for a selected building") from e
        for ch, cb, ca in building_scope_changes(ob, oa, bo, ao):
            changes.append(ch)
            if record:
                calculations.register(
                    calculations.scope_change_record(alt.id, ch, cb, ca, alt.request.snapshot_id)
                )

    return ScenarioComparison(
        base_id=base.id,
        alt_id=alt.id,
        added=[alt_sel[b] for b in sorted((set(alt_sel) - set(base_sel)) | set(switched))],
        removed=[base_sel[b] for b in sorted((set(base_sel) - set(alt_sel)) | set(switched))],
        scope_changes=changes,
        cost_delta_usd=alt.spend_usd - base.spend_usd,
        benefit_delta=alt.benefit - base.benefit,
    )
