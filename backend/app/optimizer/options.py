"""Bottom-up investment options for the planning buildings (P2-B).

Repair option: built from the building's system rows. Scope = systems whose
(post-override) condition is at least COVERAGE[REPAIR]; cost = sum of EVERY
system's cost line x COST_RANGE. A line is REPAIR_COST_USD, or
REPLACEMENT_COST_USD when an accepted override says replace. With no overrides
this reproduces the organizers' repair option (within 0.4%, see tests).

Renovate / add-renovate / replace: the organizers' $/sf ranges from
simulated_cost_options; scope = systems whose post-override condition is at
least COVERAGE[option].

Missing is not zero: a missing cost makes the option provisional (costs None),
and the optimizer must exclude it. Source rows are never edited; overrides are
applied to copies.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

from app.contracts import (
    COST_RANGE,
    COVERAGE,
    BuildingProfile,
    CostLine,
    CostScenario,
    InvestmentOption,
    Label,
    OptionKind,
    OverrideProposal,
    ReviewStatus,
    SystemLine,
)

#: simulated_cost_options.OPTION text -> OptionKind
OPTION_NAMES: dict[str, OptionKind] = {
    "Repair: Poor/Critical systems only": OptionKind.REPAIR,
    "Renovate in place": OptionKind.RENOVATE,
    "Addition / renovation": OptionKind.ADD_RENOVATE,
    "Replace (new building)": OptionKind.REPLACE,
}

OPTION_ORDER = [OptionKind.REPAIR, OptionKind.RENOVATE, OptionKind.ADD_RENOVATE, OptionKind.REPLACE]

REPAIR_COST_BASIS = (
    "Sum of every system's cost line x 0.9/1.125/1.35 (reproduces the organizers' repair option)"
)
TABLE_COST_BASIS = "Organizers' assumed 2026 $/sf range (SIMULATED)"


@dataclass(frozen=True)
class CostOptionRow:
    """One simulated_cost_options row, as published (None = missing, never 0)."""

    building_id: str
    option: str           # raw OPTION text
    cost_low_usd: Optional[float]
    cost_high_usd: Optional[float]


@dataclass(frozen=True)
class _Effective:
    """A system row after accepted overrides (the source row is untouched)."""

    system: str
    condition: Optional[int]
    cost_line: CostLine
    cost_usd: Optional[float]
    override_id: Optional[str]
    forced_in: bool  # an accepted override pulled it into scope


def coverage_text(kind: OptionKind) -> str:
    return f"Fixes systems at condition {COVERAGE[kind]}-5 (ASSUMPTION)"


def option_kind(raw_name: str) -> OptionKind:
    """Map an OPTION text to OptionKind. Unknown names raise: never drop silently."""
    try:
        return OPTION_NAMES[raw_name.strip()]
    except KeyError as e:
        raise ValueError(f"unknown cost option name: {raw_name!r}") from e


def accepted_by_system(
    overrides: Iterable[OverrideProposal], building_id: str
) -> dict[str, OverrideProposal]:
    """Accepted overrides for one building, keyed by system. Only ACCEPTED counts."""
    out: dict[str, OverrideProposal] = {}
    for o in overrides:
        if o.building_id != building_id or o.status != ReviewStatus.ACCEPTED:
            continue
        if o.system in out:
            raise ValueError(
                f"two accepted overrides for {building_id} / {o.system}: {out[o.system].id}, {o.id}"
            )
        out[o.system] = o
    return out


def _effective_systems(
    profile: BuildingProfile, overrides: dict[str, OverrideProposal]
) -> list[_Effective]:
    out = []
    for s in sorted(profile.systems, key=lambda s: s.system):
        cond, line, oid, forced = s.condition, CostLine.REPAIR, None, False
        o = overrides.get(s.system)
        if o is not None:
            oid = o.id
            if o.proposed_condition is not None:
                cond = o.proposed_condition
            if o.proposed_cost_line is not None:
                line = o.proposed_cost_line
            forced = line == CostLine.REPLACEMENT
        cost = s.replacement_cost_usd if line == CostLine.REPLACEMENT else s.repair_cost_usd
        out.append(_Effective(s.system, cond, line, cost, oid, forced))
    unknown = set(overrides) - {s.system for s in profile.systems}
    if unknown:
        raise ValueError(f"accepted override for unknown system(s) at {profile.building_id}: {sorted(unknown)}")
    return out


def _covered(e: _Effective, kind: OptionKind) -> bool:
    if e.forced_in:
        return True
    return e.condition is not None and e.condition >= COVERAGE[kind]


def build_repair_option(
    profile: BuildingProfile, overrides: Iterable[OverrideProposal] = ()
) -> InvestmentOption:
    eff = _effective_systems(profile, accepted_by_system(overrides, profile.building_id))
    lines = [
        SystemLine(
            system=e.system,
            condition=e.condition,
            in_scope=_covered(e, OptionKind.REPAIR),
            cost_line=e.cost_line,
            cost_usd=e.cost_usd,
            override_id=e.override_id,
        )
        for e in eff
    ]
    missing = [l.system for l in lines if l.cost_usd is None]
    basis = REPAIR_COST_BASIS
    replaced = [l for l in lines if l.cost_line == CostLine.REPLACEMENT]
    if replaced:
        basis += "; replacement line via accepted override: " + ", ".join(
            f"{l.system} ({l.override_id})" for l in replaced
        )
    if not lines:
        missing = ["(no system rows)"]
    if missing:
        basis += "; PROVISIONAL: missing cost line for " + ", ".join(missing)
        lo = mid = hi = None
    else:
        total = sum(l.cost_usd for l in lines)  # type: ignore[misc]
        lo = round(total * COST_RANGE[CostScenario.LOW])
        mid = round(total * COST_RANGE[CostScenario.MID])
        hi = round(total * COST_RANGE[CostScenario.HIGH])
    return InvestmentOption(
        building_id=profile.building_id,
        option=OptionKind.REPAIR,
        scope_systems=[l.system for l in lines if l.in_scope],
        lines=lines,
        cost_low=lo,
        cost_mid=mid,
        cost_high=hi,
        cost_basis=basis,
        coverage_assumption=coverage_text(OptionKind.REPAIR),
        provisional=bool(missing),
        label=Label.SIMULATED,
    )


def build_table_option(
    profile: BuildingProfile,
    kind: OptionKind,
    row: Optional[CostOptionRow],
    overrides: Iterable[OverrideProposal] = (),
) -> InvestmentOption:
    if kind == OptionKind.REPAIR:
        raise ValueError("repair is built bottom-up; use build_repair_option")
    eff = _effective_systems(profile, accepted_by_system(overrides, profile.building_id))
    lo = row.cost_low_usd if row else None
    hi = row.cost_high_usd if row else None
    provisional = lo is None or hi is None
    basis = TABLE_COST_BASIS
    if provisional:
        basis += "; PROVISIONAL: cost range missing in simulated_cost_options"
    return InvestmentOption(
        building_id=profile.building_id,
        option=kind,
        scope_systems=[e.system for e in eff if _covered(e, kind)],
        cost_low=None if provisional else lo,
        cost_mid=None if provisional else (lo + hi) / 2,  # type: ignore[operator]
        cost_high=None if provisional else hi,
        cost_basis=basis,
        coverage_assumption=coverage_text(kind),
        provisional=provisional,
        label=Label.SIMULATED,
    )


def build_options(
    profiles: Iterable[BuildingProfile],
    cost_rows: Iterable[CostOptionRow],
    overrides: Iterable[OverrideProposal] = (),
) -> list[InvestmentOption]:
    """All four options per building, in OPTION_ORDER. Provisional options are kept
    (flagged) so the UI can show them; the optimizer must skip them."""
    overrides = list(overrides)
    by_bid: dict[str, dict[OptionKind, CostOptionRow]] = {}
    for r in cost_rows:
        kind = option_kind(r.option)
        slot = by_bid.setdefault(r.building_id, {})
        if kind in slot:
            raise ValueError(f"duplicate cost option row {r.building_id} / {r.option}")
        slot[kind] = r
    out: list[InvestmentOption] = []
    for p in profiles:
        out.append(build_repair_option(p, overrides))
        rows = by_bid.get(p.building_id, {})
        for kind in OPTION_ORDER[1:]:
            out.append(build_table_option(p, kind, rows.get(kind), overrides))
    return out


def repair_check(option: InvestmentOption, row: Optional[CostOptionRow]) -> Optional[float]:
    """Relative deviation of a bottom-up repair option from the organizers' figure
    (max over low and high). None when either side is missing."""
    if row is None or option.provisional or row.cost_low_usd is None or row.cost_high_usd is None:
        return None
    devs = []
    for ours, theirs in ((option.cost_low, row.cost_low_usd), (option.cost_high, row.cost_high_usd)):
        if not theirs:
            return None
        devs.append(abs(ours - theirs) / theirs)  # type: ignore[operator]
    return max(devs)


# ---------------------------------------------------------------------------
# Live wiring (Person 1's data + governance modules). Kept thin and separate
# so everything above is testable without the database.
# ---------------------------------------------------------------------------


def get_options(snapshot_id: str, building_id: Optional[str] = None) -> list[InvestmentOption]:
    """Options for the planning buildings under a snapshot's accepted overrides."""
    from app.optimizer import sources

    profiles = sources.planning_profiles()
    if building_id is not None:
        profiles = [p for p in profiles if p.building_id == building_id]
        if not profiles:
            raise KeyError(f"{building_id} is not a planning building")
    ids = {p.building_id for p in profiles}
    rows = [r for r in sources.cost_option_rows() if r.building_id in ids]
    opts = build_options(profiles, rows, sources.snapshot_overrides(snapshot_id))
    note = sources.overrides_note(snapshot_id)
    if note:
        opts = [o.model_copy(update={"cost_basis": f"{o.cost_basis}; {note}"}) for o in opts]
    _record_costs(opts, snapshot_id)
    return opts


def _record_costs(opts: list[InvestmentOption], snapshot_id: str) -> None:
    from app.optimizer import calculations

    for o in opts:
        for sc in CostScenario:
            calculations.register(calculations.option_cost_record(o, snapshot_id, sc))
