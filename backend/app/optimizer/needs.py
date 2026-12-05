"""Needs and benefit weights for the portfolio optimizer (Person 2, P2-A).

A *need* is one building system at condition NEED_MIN_CONDITION or worse.
Conditions come from the snapshot's bottom-up repair option lines, so an
accepted override (e.g. a boiler re-rated 2 -> 5) flows into the needs.

Every rule here is a labeled policy ASSUMPTION shown in the UI, not data.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.contracts import COVERAGE, InvestmentOption, OptionKind

#: A system is a need when its condition is at least this (3 = Fair). ASSUMPTION.
NEED_MIN_CONDITION: int = 3

#: Mandatory needs: a life-safety system at condition 5 (Critical, "Immediate"). ASSUMPTION.
MANDATORY_GROUPS: frozenset[str] = frozenset({"Life safety"})
MANDATORY_MIN_CONDITION: int = 5

#: Weight keys the API accepts (missing keys mean 0, except severity which defaults to 1).
WEIGHT_KEYS = ("severity", "life_safety", "hvac")
DEFAULT_WEIGHTS: dict[str, float] = {"severity": 1.0, "life_safety": 2.0, "hvac": 1.5}

#: System -> group, as published in simulated_building_systems.SYSTEM_GROUP (18 systems).
#: Used only when the caller does not pass groups from the data module.
SYSTEM_GROUPS: dict[str, str] = {
    "Accessibility (entrances, toilets, routes)": "Accessibility",
    "Elevator / vertical access": "Conveying",
    "Electrical service & distribution": "Electrical",
    "Lighting": "Electrical",
    "Exterior walls & masonry": "Envelope",
    "Roof": "Envelope",
    "Windows & exterior doors": "Envelope",
    "Boiler / heating plant": "HVAC",
    "Controls / building automation": "HVAC",
    "Cooling": "HVAC",
    "Heating distribution (piping, radiators)": "HVAC",
    "Ventilation / air handling": "HVAC",
    "Fire alarm & life safety": "Life safety",
    "Fire sprinklers": "Life safety",
    "Plumbing distribution": "Plumbing",
    "Toilets & plumbing fixtures": "Plumbing",
    "Secure entry": "Security",
    "Site paving, play areas & drainage": "Site",
}

BENEFIT_FORMULA = (
    "need value = severity x (condition - 2) + life_safety x [group = Life safety] + hvac x [group = HVAC]; "
    "benefit = sum of values of needs the option covers"
)


@dataclass(frozen=True)
class Need:
    building_id: str
    system: str
    group: str
    condition: int
    value: float
    mandatory: bool
    override_id: str | None = None

    @property
    def id(self) -> str:
        return f"{self.building_id}/{self.system}"


@dataclass
class NeedSet:
    needs: list[Need] = field(default_factory=list)
    #: building_id -> reason it has no needs computed (missing data is surfaced, never zero)
    missing: dict[str, str] = field(default_factory=dict)

    def for_building(self, building_id: str) -> list[Need]:
        return [n for n in self.needs if n.building_id == building_id]


def need_value(condition: int, group: str, weights: dict[str, float]) -> float:
    sev = weights.get("severity", 1.0)
    v = sev * (condition - 2)
    if group == "Life safety":
        v += weights.get("life_safety", 0.0)
    if group == "HVAC":
        v += weights.get("hvac", 0.0)
    return float(v)


def covers(option: OptionKind, condition: int) -> bool:
    """Coverage assumption from contracts.COVERAGE."""
    return condition >= COVERAGE[option]


def validate_weights(weights: dict[str, float]) -> list[str]:
    errs = []
    for k, v in weights.items():
        if k not in WEIGHT_KEYS:
            errs.append(f"unknown weight '{k}' (allowed: {', '.join(WEIGHT_KEYS)})")
        elif v is None or v < 0:
            errs.append(f"weight '{k}' must be >= 0")
    return errs


def build_needs(
    options: list[InvestmentOption],
    weights: dict[str, float],
    system_groups: dict[tuple[str, str], str] | dict[str, str] | None = None,
) -> NeedSet:
    """Needs per building from each building's bottom-up repair option lines.

    system_groups: either {system: group} or {(building_id, system): group}; falls back
    to SYSTEM_GROUPS. A system with no known condition is reported missing, not skipped silently.
    """
    groups = system_groups or {}
    out = NeedSet()
    buildings = sorted({o.building_id for o in options})
    repair = {o.building_id: o for o in options if o.option == OptionKind.REPAIR}
    for bid in buildings:
        opt = repair.get(bid)
        if opt is None or not opt.lines:
            out.missing[bid] = "no bottom-up repair option lines: system conditions unknown"
            continue
        unknown = []
        for line in opt.lines:
            if line.condition is None:
                unknown.append(line.system)
                continue
            if line.condition < NEED_MIN_CONDITION:
                continue
            g = groups.get((bid, line.system)) or groups.get(line.system) or SYSTEM_GROUPS.get(line.system, "Other")
            out.needs.append(
                Need(
                    building_id=bid,
                    system=line.system,
                    group=g,
                    condition=line.condition,
                    value=need_value(line.condition, g, weights),
                    mandatory=g in MANDATORY_GROUPS and line.condition >= MANDATORY_MIN_CONDITION,
                    override_id=line.override_id,
                )
            )
        if unknown:
            out.missing[bid] = "condition missing for: " + ", ".join(unknown)
    return out
