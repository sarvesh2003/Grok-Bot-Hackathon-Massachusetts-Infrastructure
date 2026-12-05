"""Deterministic conflicts between source evidence and planning inputs.

find_conflicts is pure: it reads source data and returns proposals without writing
anything. sync_conflicts registers only proposals that are not already in governance.
"""

from __future__ import annotations

import re
from collections import defaultdict

from app.contracts import CostLine, OverrideProposal, ReviewStatus, SourceType, SystemCondition
from app.data import data_dir, get_building_profile, get_evidence_records, list_building_profiles
from app.data.minutes import MINUTES_DIR, _building_matches, _match_building, extract_minute_bullets
from app.evidence.signals import PatternSignal, attribute_system, building_specific_signals

# Signal thresholds live in signals.py; re-exported so all rule constants read from one place.
from app.evidence.signals import MIN_SIGNAL_TICKETS, RARE_TEMPLATE_MAX_BUILDINGS  # noqa: E402,F401
MIN_PATTERN_TICKETS = 20
GOOD_CONDITION_MAX = 2
EMERGENCY_SHARE_FOR_CRITICAL = 0.25
ASSESSMENT_SOURCE_RE = r"\b(consultant|assessment|assessor|inspector|inspection|engineer)\b"
DEFICIENCY_RE = r"\b(leak\w*|fail\w*|broken|outage\w*|end of life|deteriorat\w*|crack\w*|not working|unreliable)\b"

_TICKET_UNCERTAINTY = (
    "Tickets are a signal, not an engineering rating; staff should confirm with an inspection "
    "before the plan relies on this."
)
_ASSESSMENT_UNCERTAINTY = "Which source is current is unknown; staff must check before either value is used."


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _systems_by_building(building_ids: set[str]) -> dict[str, dict[str, SystemCondition]]:
    systems: dict[str, dict[str, SystemCondition]] = {}
    for building_id in sorted(building_ids):
        profile = get_building_profile(building_id)
        if profile is not None:
            systems[building_id] = {system.system: system for system in profile.systems}
    return systems


def _table_description(system: SystemCondition) -> str:
    pieces = [f"rated {system.condition}" if system.condition is not None else "rating missing"]
    if system.condition_label:
        pieces[0] += f" ({system.condition_label})"
    pieces[0] += f" [{system.label.value}]"
    if system.installed is not None:
        pieces.append(f"installed {system.installed}")
    else:
        pieces.append("installed year missing")
    if system.assessed_by:
        pieces.append(f"assessed by {system.assessed_by}")
    return "; ".join(pieces)


def _minutes_triggers(building_id: str | None) -> dict[tuple[str, str], list[dict[str, object]]]:
    """Assessment/deficiency remarks in minutes, grouped by building/system and exact bullet."""

    assessment = re.compile(ASSESSMENT_SOURCE_RE, re.IGNORECASE)
    deficiency = re.compile(DEFICIENCY_RE, re.IGNORECASE)
    buildings = _building_matches()
    by_text: dict[tuple[str, str, str], dict[str, object]] = {}
    for mention in extract_minute_bullets(data_dir() / MINUTES_DIR):
        text = mention.text
        if not assessment.search(text) or not deficiency.search(text):
            continue
        bid = _match_building(text, buildings)
        if bid is None or (building_id is not None and bid != building_id):
            continue
        system = attribute_system(text)
        if system is None:
            continue
        key = (bid, system, text)
        group = by_text.setdefault(
            key,
            {"text": text, "dates": [], "sources": [], "pages": []},
        )
        dates = group["dates"]
        sources = group["sources"]
        pages = group["pages"]
        assert isinstance(dates, list) and isinstance(sources, list) and isinstance(pages, list)
        if mention.meeting_date not in dates:
            dates.append(mention.meeting_date)
        if mention.source_id not in sources:
            sources.append(mention.source_id)
        pages.append(mention.page)

    grouped: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
    for (bid, system, _text), group in sorted(by_text.items()):
        dates = group["dates"]
        assert isinstance(dates, list)
        group["dates"] = sorted(dates)
        grouped[(bid, system)].append(group)
    return dict(grouped)


def _consultant_discrepancies(building_id: str | None) -> dict[tuple[str, str], list[object]]:
    try:
        from app.extraction.evidence import compare_to_table
    except ImportError:
        return {}

    if building_id is not None:
        candidates = [building_id]
    else:
        candidates = [profile.building_id for profile in list_building_profiles()]
    grouped: dict[tuple[str, str], list[object]] = defaultdict(list)
    for bid in candidates:
        for discrepancy in compare_to_table(bid).discrepancies:
            grouped[(bid, discrepancy.system)].append(discrepancy)
    return dict(grouped)


def _int_1_to_5(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        number = int(value)
    except ValueError:
        return None
    return number if 1 <= number <= 5 else None


def _assessment_proposal(
    building_id: str,
    system_name: str,
    table: SystemCondition,
    discrepancies: list[object],
    minute_groups: list[dict[str, object]],
) -> OverrideProposal:
    condition_discrepancy = next(
        (item for item in discrepancies if getattr(item, "field", None) == "condition"),
        None,
    )
    proposed_condition = (
        _int_1_to_5(getattr(condition_discrepancy, "pdf_value_mapped", None))
        if condition_discrepancy is not None
        else None
    )

    evidence_ids: list[str] = []
    for discrepancy in discrepancies:
        evidence_ids.extend(getattr(discrepancy, "evidence_ids", []))
    records = get_evidence_records(building_id, system_name)
    if not discrepancies:
        evidence_ids.extend(record.id for record in records if record.source_type is SourceType.SYSTEM_TABLE)
    evidence_ids.extend(record.id for record in records if record.source_type is SourceType.MINUTES_PDF)

    parts = [f"Assessment conflict for {system_name}: the system table is {_table_description(table)}."]
    if discrepancies:
        lines = []
        for discrepancy in sorted(discrepancies, key=lambda item: getattr(item, "field", "")):
            lines.append(
                f"{getattr(discrepancy, 'field')}: table value {getattr(discrepancy, 'table_value')} vs "
                f"PDF value {getattr(discrepancy, 'pdf_value')} as printed "
                f"(mapped {getattr(discrepancy, 'pdf_value_mapped')}; {getattr(discrepancy, 'mapping_rule')}), "
                f"{getattr(discrepancy, 'source_id')} p{getattr(discrepancy, 'page')}"
            )
        parts.append("Consultant PDF discrepancies: " + "; ".join(lines) + ".")
    if minute_groups:
        quotes = []
        for group in sorted(minute_groups, key=lambda item: str(item["text"])):
            dates = ", ".join(str(date) for date in group["dates"])
            sources = ", ".join(str(source) for source in group["sources"])
            quotes.append(f"“{group['text']}” ({dates}; {sources})")
        parts.append("Meeting minutes quote: " + "; ".join(quotes) + ".")
    parts.append("The system does not pick one; staff must confirm which is current.")

    return OverrideProposal(
        id=f"ovr-{_slug(building_id)}-{_slug(system_name)}-assessment-conflict",
        building_id=building_id,
        system=system_name,
        field="condition",
        original=None if table.condition is None else str(table.condition),
        proposed=None if proposed_condition is None else str(proposed_condition),
        proposed_condition=proposed_condition,
        proposed_cost_line=None,
        evidence_ids=_unique(evidence_ids),
        reason=" ".join(parts),
        uncertainty=_ASSESSMENT_UNCERTAINTY,
        status=ReviewStatus.ESCALATED,
    )


def _ticket_proposal(
    building_id: str,
    system_name: str,
    table: SystemCondition,
    signals: list[PatternSignal],
) -> OverrideProposal:
    ordered = sorted(signals, key=lambda item: (-item.count, item.template))
    total = sum(item.count for item in ordered)
    emergency = sum(item.emergency_count for item in ordered)
    proposed_condition = 5 if emergency / total >= EMERGENCY_SHARE_FOR_CRITICAL else 4
    starts = [item.first_opened for item in ordered if item.first_opened]
    ends = [item.last_opened for item in ordered if item.last_opened]
    span = f" from {min(starts)} to {max(ends)}" if starts and ends else ""
    top = ordered[:2]
    top_text = "; ".join(
        f"“{item.template}” ({item.count}; {item.emergency_count} emergency)" for item in top
    )
    records = get_evidence_records(building_id, system_name)
    work_order_record = next((record for record in records if record.source_type is SourceType.WORK_ORDER), None)
    work_order_sentence = ""
    if work_order_record is not None and work_order_record.value is not None:
        work_order_sentence = (
            f" The cited work-order evidence record counts {work_order_record.value} tickets "
            "matching this system's terms."
        )
    reason = (
        f"The system table is {_table_description(table)}. Building-specific work-order patterns "
        f"total {total} tickets across {len(ordered)} patterns ({emergency} emergency){span}. "
        f"Top patterns: {top_text}.{work_order_sentence} "
        "Rule: when tickets in building-specific patterns reach 20 while the system table says Good "
        "(condition 1-2), propose condition 4, or condition 5 when at least 25% are emergency tickets."
    )
    return OverrideProposal(
        id=f"ovr-{_slug(building_id)}-{_slug(system_name)}-condition",
        building_id=building_id,
        system=system_name,
        field="condition",
        original=None if table.condition is None else str(table.condition),
        proposed=str(proposed_condition),
        proposed_condition=proposed_condition,
        proposed_cost_line=CostLine.REPLACEMENT if proposed_condition == 5 else None,
        evidence_ids=[record.id for record in records],
        reason=reason,
        uncertainty=_TICKET_UNCERTAINTY,
        status=ReviewStatus.PROPOSED,
    )


def find_conflicts(building_id: str | None = None) -> list[OverrideProposal]:
    """Find deterministic conflicts. Pure: no governance writes."""

    if building_id is not None and get_building_profile(building_id) is None:
        return []

    signals = building_specific_signals(building_id)
    signal_groups: dict[tuple[str, str], list[PatternSignal]] = defaultdict(list)
    for signal in signals:
        signal_groups[(signal.building_id, signal.system)].append(signal)

    discrepancies = _consultant_discrepancies(building_id)
    minute_groups = _minutes_triggers(building_id)

    candidate_ids = {bid for bid, _system in signal_groups} | {bid for bid, _system in discrepancies} | {
        bid for bid, _system in minute_groups
    }
    systems = _systems_by_building(candidate_ids)

    escalated_keys: set[tuple[str, str]] = set()
    proposals: list[OverrideProposal] = []

    for key in sorted(set(discrepancies) | set(minute_groups)):
        bid, system_name = key
        table = systems.get(bid, {}).get(system_name)
        if table is None:
            continue
        minutes = minute_groups.get(key, [])
        # A minutes-only trigger means a deficiency claim against a Good table rating.
        # PDF discrepancies are already direct source disagreement and do not need that gate.
        if not discrepancies.get(key) and (table.condition is None or table.condition > GOOD_CONDITION_MAX):
            continue
        proposals.append(
            _assessment_proposal(bid, system_name, table, discrepancies.get(key, []), minutes)
        )
        escalated_keys.add(key)

    for key in sorted(signal_groups):
        if key in escalated_keys:
            continue
        bid, system_name = key
        table = systems.get(bid, {}).get(system_name)
        if table is None or table.condition is None or table.condition > GOOD_CONDITION_MAX:
            continue
        group = sorted(signal_groups[key], key=lambda item: (-item.count, item.template))
        if sum(item.count for item in group) < MIN_PATTERN_TICKETS:
            continue
        proposals.append(_ticket_proposal(bid, system_name, table, group))

    return sorted(proposals, key=lambda item: (item.building_id, item.system, item.id))


def sync_conflicts(building_id: str | None = None) -> list[OverrideProposal]:
    """Register newly found proposals; never overwrite or recreate a reviewed one."""

    from app.governance.overrides import get_override, register_proposal

    stored: list[OverrideProposal] = []
    for proposal in find_conflicts(building_id):
        try:
            stored.append(get_override(proposal.id))
        except KeyError:
            stored.append(register_proposal(proposal, actor="system"))
    return stored
