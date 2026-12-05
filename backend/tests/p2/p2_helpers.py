"""Synthetic instance helpers for P2 tests."""
import random

from app.contracts import (
    COST_RANGE,
    CostLine,
    CostScenario,
    InvestmentOption,
    OptionKind,
    SystemLine,
)
from app.optimizer.needs import SYSTEM_GROUPS

SYSTEMS = sorted(SYSTEM_GROUPS)


def make_instance(rng: random.Random, n_buildings: int, provisional_rate: float = 0.0, missing_rate: float = 0.0):
    """Synthetic options shaped like the real ones (bottom-up repair + three ranged options)."""
    options = []
    for b in range(n_buildings):
        bid = f"T-{b:03d}"
        lines, total = [], 0.0
        for s in SYSTEMS:
            cond = None if rng.random() < missing_rate else rng.choices([1, 2, 3, 4, 5], [1, 7, 5, 4, 2])[0]
            cost = float(rng.randrange(0, 4_000_000, 1000))
            total += cost
            lines.append(SystemLine(system=s, condition=cond, in_scope=(cond or 0) >= 4, cost_line=CostLine.REPAIR, cost_usd=cost))
        options.append(InvestmentOption(
            building_id=bid, option=OptionKind.REPAIR, scope_systems=[l.system for l in lines if l.in_scope], lines=lines,
            cost_low=total * COST_RANGE[CostScenario.LOW], cost_mid=total * COST_RANGE[CostScenario.MID],
            cost_high=total * COST_RANGE[CostScenario.HIGH], cost_basis="synthetic", coverage_assumption="4-5"))
        base = rng.uniform(5e6, 60e6)
        for kind, mult, cov in [(OptionKind.RENOVATE, 1.0, 3), (OptionKind.ADD_RENOVATE, 1.5, 1), (OptionKind.REPLACE, 1.9, 1)]:
            lo, hi = base * mult, base * mult * 1.35
            prov = rng.random() < provisional_rate
            options.append(InvestmentOption(
                building_id=bid, option=kind,
                scope_systems=[l.system for l in lines if (l.condition or 0) >= cov],
                cost_low=None if prov else lo, cost_mid=None if prov else (lo + hi) / 2, cost_high=None if prov else hi,
                cost_basis="synthetic", coverage_assumption=f"{cov}-5", provisional=prov))
    return options


