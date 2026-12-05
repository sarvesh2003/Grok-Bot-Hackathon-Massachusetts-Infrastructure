"""CalculationRecord registry for key planning numbers (P2-B).

In-memory, keyed by deterministic ids so the UI can link to a number without a
round trip: see scope_change_calc_id / option_cost_calc_id.
"""

from __future__ import annotations

import re
import threading
from typing import Optional

from app.contracts import (
    COST_RANGE,
    CostLine,
    CostScenario,
    CalculationRecord,
    InvestmentOption,
    Label,
    ScopeChange,
)

_lock = threading.Lock()
_records: dict[str, CalculationRecord] = {}


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def scope_change_calc_id(alt_id: str, building_id: str, system: str) -> str:
    return f"calc-scope-{alt_id}-{building_id}-{_slug(system)}"


def option_cost_calc_id(snapshot_id: Optional[str], building_id: str, option: str, scenario: CostScenario) -> str:
    return f"calc-option-{snapshot_id or 'none'}-{building_id}-{option}-{scenario.value}"


def register(rec: CalculationRecord) -> CalculationRecord:
    with _lock:
        _records[rec.id] = rec
    return rec


def get(calc_id: str) -> CalculationRecord:
    with _lock:
        return _records[calc_id]


def clear() -> None:
    with _lock:
        _records.clear()


def scope_change_record(
    alt_id: str,
    change: ScopeChange,
    cost_before: Optional[float],
    cost_after: Optional[float],
    snapshot_id: Optional[str],
) -> CalculationRecord:
    """Record for one scope change's line-item delta. verified = independent recomputation
    of the delta and its low/mid/high range matched the ScopeChange values."""
    name = lambda line: "REPLACEMENT_COST_USD" if line == CostLine.REPLACEMENT else "REPAIR_COST_USD"  # noqa: E731
    b, a = name(change.cost_line_before), name(change.cost_line_after)
    if b == a:
        b, a = b + " (before)", a + " (after)"
    verified = False
    if cost_before is not None and cost_after is not None:
        d = cost_after - cost_before
        verified = abs(d - change.delta_line_usd) < 0.5 and all(
            abs(d * COST_RANGE[s] - v) < 0.5
            for s, v in (
                (CostScenario.LOW, change.delta_low_usd),
                (CostScenario.MID, change.delta_mid_usd),
                (CostScenario.HIGH, change.delta_high_usd),
            )
        )
    assumptions = [f"Cost range multipliers {', '.join(f'{k.value} x{v}' for k, v in COST_RANGE.items())}"]
    if change.override_id:
        assumptions.insert(0, f"Accepted override {change.override_id}: {change.cost_line_after.value} line")
    else:
        assumptions.insert(0, "No accepted override behind this change (option switch or coverage change)")
    return CalculationRecord(
        id=scope_change_calc_id(alt_id, change.building_id, change.system),
        value=change.delta_line_usd,
        unit="USD",
        formula=f"{a} - {b}",
        inputs={a: cost_after, b: cost_before},
        source_ids=[f"simulated_building_systems:{change.building_id}/{change.system}"],
        assumptions=assumptions,
        snapshot_id=snapshot_id,
        label=Label.DERIVED,
        verified=verified,
    )


def option_cost_record(
    option: InvestmentOption, snapshot_id: Optional[str], scenario: CostScenario = CostScenario.MID
) -> CalculationRecord:
    """How one option's cost was built (bottom-up lines for repair, $/sf range otherwise)."""
    value = {CostScenario.LOW: option.cost_low, CostScenario.MID: option.cost_mid, CostScenario.HIGH: option.cost_high}[scenario]
    if option.lines:
        inputs = {f"{l.system} [{l.cost_line.value}]": l.cost_usd for l in option.lines}
        total = None if any(v is None for v in inputs.values()) else sum(inputs.values())  # type: ignore[arg-type]
        inputs["multiplier"] = COST_RANGE[scenario]
        formula = f"sum(cost lines) x {COST_RANGE[scenario]}"
        verified = total is not None and value is not None and abs(round(total * COST_RANGE[scenario]) - value) < 0.5
        sources = [f"simulated_building_systems:{option.building_id}"]
    else:
        inputs = {"COST_LOW_USD": option.cost_low, "COST_HIGH_USD": option.cost_high}
        formula = {
            CostScenario.LOW: "COST_LOW_USD",
            CostScenario.MID: "(COST_LOW_USD + COST_HIGH_USD) / 2",
            CostScenario.HIGH: "COST_HIGH_USD",
        }[scenario]
        verified = False
        if value is not None and option.cost_low is not None and option.cost_high is not None:
            expect = {CostScenario.LOW: option.cost_low, CostScenario.HIGH: option.cost_high,
                      CostScenario.MID: (option.cost_low + option.cost_high) / 2}[scenario]
            verified = abs(expect - value) < 0.5
        sources = [f"simulated_cost_options:{option.building_id}/{option.option.value}"]
    return CalculationRecord(
        id=option_cost_calc_id(snapshot_id, option.building_id, option.option.value, scenario),
        value=value,
        unit="USD",
        formula=formula,
        inputs=inputs,
        source_ids=sources,
        assumptions=[option.cost_basis, option.coverage_assumption],
        snapshot_id=snapshot_id,
        label=Label.DERIVED,
        verified=verified,
    )
