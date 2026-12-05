"""Brute-force reference solver for small instances (Person 2, P2-A).

Enumerates every assignment of (no option | one option) per building and keeps
the best feasible one: max benefit, then least spend. Exponential; use for
<= ~8 buildings in tests and timing comparisons only.
"""

from __future__ import annotations

import itertools

from app.contracts import COVERAGE, InvestmentOption, OptionKind, PortfolioRequest
from app.optimizer.needs import NeedSet


def _cost(o: InvestmentOption, req: PortfolioRequest) -> float | None:
    v = {"low": o.cost_low, "mid": o.cost_mid, "high": o.cost_high}[req.cost_scenario.value]
    if v is None:
        return None
    return float(v) if o.option == OptionKind.REPAIR else float(v) * (1 - req.msba_rate)


def brute_force(options: list[InvestmentOption], req: PortfolioRequest, needs: NeedSet):
    """Returns (best_benefit, best_spend, {building: option}) or None if infeasible."""
    forced = {(b, OptionKind(o)) for b, o in req.forced}
    excluded = {(b, OptionKind(o)) for b, o in req.excluded}
    buildings = sorted({o.building_id for o in options})
    choices: list[list[tuple[OptionKind | None, float, float]]] = []
    for b in buildings:
        bneeds = needs.for_building(b)
        row: list[tuple[OptionKind | None, float, float]] = []
        forced_here = [o for (fb, o) in forced if fb == b]
        if not forced_here:
            row.append((None, 0.0, 0.0))
        for o in options:
            if o.building_id != b or o.provisional or (b, o.option) in excluded:
                continue
            if forced_here and o.option not in forced_here:
                continue
            c = _cost(o, req)
            if c is None:
                continue
            ben = sum(n.value for n in bneeds if n.condition >= COVERAGE[o.option])
            row.append((o.option, c, ben))
        if not row:
            return None
        choices.append(row)

    mand = [(n.building_id, n.condition) for n in needs.needs if n.mandatory and n.building_id in buildings]
    best = None
    for combo in itertools.product(*choices):
        spend = sum(c for _, c, _ in combo)
        if spend > req.budget_usd + 1.0:
            continue
        pick = {b: ch[0] for b, ch in zip(buildings, combo) if ch[0] is not None}
        if any(not (b in pick and cond >= COVERAGE[pick[b]]) for b, cond in mand):
            continue
        if len({b for b, _ in forced}) != len(forced):
            return None
        ben = sum(x for _, _, x in combo)
        key = (round(ben, 9), -round(spend, 2))
        if best is None or key > best[0]:
            best = (key, ben, spend, pick)
    if best is None:
        return None
    return best[1], best[2], best[3]
