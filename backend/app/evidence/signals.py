"""Repeated building-specific work-order patterns, attributed to systems deterministically."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from app.data.work_orders import list_work_orders

RARE_TEMPLATE_MAX_BUILDINGS = 3
MIN_SIGNAL_TICKETS = 5


def template_of(description: str) -> str:
    return re.sub(r"\d+", "#", description.strip())


def attribute_system(text: str) -> str | None:
    """Attribute free text to exactly one system using ordered keyword rules."""

    folded = text.casefold()
    folded = re.sub(r"\b(in|near|at) the boiler room\b", " ", folded)
    folded = re.sub(r"\bboiler (is )?(running|operating) normally\b", " ", folded)
    rules = (
        ("Heating distribution (piping, radiators)", r"steam trap|radiator|uneven heat|heating distribution|heating pipe"),
        ("Controls / building automation", r"thermostat|\bcontrols?\b|building automation|temperature sensor"),
        ("Boiler / heating plant", r"boiler|flame failure|no heat building-wide|heating plant"),
        ("Cooling", r"chiller|cooling|air condition"),
        ("Ventilation / air handling", r"unit ventilator|ventilation|air handl|exhaust fan"),
        ("Roof", r"\broof"),
        ("Windows & exterior doors", r"window|exterior door"),
        ("Fire sprinklers", r"sprinkler"),
        ("Fire alarm & life safety", r"fire alarm|exit sign|fire door|life safety"),
        ("Elevator / vertical access", r"elevator|wheelchair lift"),
        ("Toilets & plumbing fixtures", r"toilet|sink|faucet|bottle filler|fixture"),
        ("Plumbing distribution", r"water pressure|plumbing|sewer|pipe burst"),
        ("Lighting", r"lights? out|lighting|light fixture"),
        ("Electrical service & distribution", r"outlet|breaker|electrical|power outage"),
        ("Secure entry", r"secure entry|door lock|intercom|buzzer"),
        ("Site paving, play areas & drainage", r"fence|play yard|paving|trip hazard|snow|drainage|parking"),
        ("Exterior walls & masonry", r"masonry|brick|facade|exterior wall"),
        ("Accessibility (entrances, toilets, routes)", r"accessib|wheelchair|ramp"),
    )
    for system, pattern in rules:
        if re.search(pattern, folded):
            return system
    return None


@dataclass(frozen=True)
class PatternSignal:
    building_id: str
    system: str
    template: str
    count: int
    emergency_count: int
    district_buildings: int
    first_opened: str | None
    last_opened: str | None
    example_ids: tuple[str, ...]


@dataclass(frozen=True)
class _Group:
    building_id: str
    template: str
    count: int
    emergency_count: int
    first_opened: str | None
    last_opened: str | None
    example_ids: tuple[str, ...]


@lru_cache(maxsize=1)
def _district_groups() -> tuple[dict[tuple[str, str], _Group], dict[str, frozenset[str]]]:
    grouped: dict[tuple[str, str], dict[str, object]] = {}
    template_buildings: dict[str, set[str]] = {}
    for row in list_work_orders():
        template = template_of(row["description"])
        key = (row["building_id"], template)
        template_buildings.setdefault(template, set()).add(row["building_id"])
        group = grouped.setdefault(
            key,
            {"count": 0, "emergency_count": 0, "dates": [], "example_ids": []},
        )
        group["count"] = int(group["count"]) + 1
        if row["priority"] == "Emergency":
            group["emergency_count"] = int(group["emergency_count"]) + 1
        if row["date_opened"]:
            cast = group["dates"]
            assert isinstance(cast, list)
            cast.append(row["date_opened"])
        ids = group["example_ids"]
        assert isinstance(ids, list)
        if len(ids) < 5:
            ids.append(row["work_order_id"])

    frozen: dict[tuple[str, str], _Group] = {}
    for (building_id, template), group in grouped.items():
        dates = sorted(group["dates"])
        frozen[(building_id, template)] = _Group(
            building_id=building_id,
            template=template,
            count=int(group["count"]),
            emergency_count=int(group["emergency_count"]),
            first_opened=dates[0] if dates else None,
            last_opened=dates[-1] if dates else None,
            example_ids=tuple(group["example_ids"]),
        )
    return frozen, {template: frozenset(ids) for template, ids in template_buildings.items()}


def building_specific_signals(building_id: str | None = None) -> list[PatternSignal]:
    """Rare repeated templates: at most three buildings district-wide and five tickets here."""

    grouped, template_buildings = _district_groups()
    signals: list[PatternSignal] = []
    for (bid, template), group in grouped.items():
        if building_id is not None and bid != building_id:
            continue
        district_buildings = len(template_buildings[template])
        if district_buildings > RARE_TEMPLATE_MAX_BUILDINGS or group.count < MIN_SIGNAL_TICKETS:
            continue
        system = attribute_system(template)
        if system is None:
            continue
        signals.append(
            PatternSignal(
                building_id=bid,
                system=system,
                template=template,
                count=group.count,
                emergency_count=group.emergency_count,
                district_buildings=district_buildings,
                first_opened=group.first_opened,
                last_opened=group.last_opened,
                example_ids=group.example_ids,
            )
        )
    return sorted(signals, key=lambda item: (item.building_id, -item.count, item.template))
