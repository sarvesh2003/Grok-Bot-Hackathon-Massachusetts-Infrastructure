"""Consultant PDF rows as cited EvidenceRecords, and PDF-vs-system-table discrepancies.

Everything here is deterministic. Values are quoted as printed (label SIMULATED: the
reports are synthetic); mapped conditions and derived install years are DERIVED and
always shown next to the printed value and the mapping rule.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from app.contracts import EvidenceRecord, Label, SourceType, SystemCondition
from app.data import get_building_profile
from app.extraction.fca import FcaReport, FcaRow, parse_report, report_for_building
from app.extraction.scales import RatingScale, map_rating

#: Installed years within this many years of each other are treated as the same
#: (firm C prints age, so its install year is derived and can be off by one).
INSTALLED_TOLERANCE_YRS = 1


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")[:56]


@lru_cache(maxsize=64)
def _cached_report(path: str, mtime: float) -> FcaReport:
    return parse_report(Path(path))


def load_report(building_id: str) -> FcaReport | None:
    """The parsed consultant report for one building, or None if there is none."""
    path = report_for_building(building_id)
    if path is None:
        return None
    return _cached_report(str(path), path.stat().st_mtime)


def derived_installed_year(report: FcaReport, row: FcaRow) -> int | None:
    """Printed install year (firm A) or site-visit year minus printed age (firm C)."""
    if row.installed is not None:
        return row.installed
    if row.age_yrs is not None and report.site_visit:
        return int(report.site_visit[:4]) - row.age_yrs
    return None


def row_excerpt(row: FcaRow) -> str:
    parts = [f"{k}: {v}" for k, v in row.cells.items() if v]
    return " | ".join(parts)


def _record(report: FcaReport, row: FcaRow, field_name: str, value: str | None) -> EvidenceRecord:
    return EvidenceRecord(
        id=f"ev-{_slug(report.building_id)}-{_slug(row.system)}-consultant-pdf-{_slug(field_name)}",
        building_id=report.building_id,
        system=row.system,
        source_type=SourceType.CONSULTANT_PDF,
        source_id=report.source_id,
        page_or_key=f"p{row.page}",
        field=field_name,
        value=value,
        observed_date=report.site_visit or report.report_date,
        excerpt=row_excerpt(row),
        label=Label.SIMULATED,
    )


def consultant_evidence(building_id: str, system: str | None = None) -> list[EvidenceRecord]:
    """Cited records for each system row of the building's consultant report (as printed)."""
    report = load_report(building_id)
    if report is None:
        return []
    records: list[EvidenceRecord] = []
    for row in report.rows:
        if system is not None and row.system != system:
            continue
        records.append(_record(report, row, f"RATING ({report.scale.value})", row.native_rating))
        if row.installed is not None:
            records.append(_record(report, row, "INSTALL_OR_LAST_REPLACED", str(row.installed)))
        if row.age_yrs is not None:
            records.append(_record(report, row, "AGE_YRS", str(row.age_yrs)))
        if row.service_life_yrs is not None:
            records.append(_record(report, row, "SERVICE_LIFE_YRS", str(row.service_life_yrs)))
        if row.deficiency:
            records.append(_record(report, row, "DEFICIENCY", row.deficiency))
        if row.repair_cost_usd is not None:
            records.append(_record(report, row, "REPAIR_COST_USD", f"{row.repair_cost_usd:.0f}"))
    return records


# ---------------------------------------------------------------------------
# Discrepancies against simulated_building_systems
# ---------------------------------------------------------------------------


@dataclass
class Discrepancy:
    """A field where the consultant PDF and the system table disagree."""

    building_id: str
    system: str
    field: str                     # "condition" or "installed"
    table_value: str | None
    pdf_value: str | None          # as printed
    pdf_value_mapped: str | None   # on the table's scale (DERIVED)
    mapping_rule: str
    source_id: str
    page: int
    pdf_excerpt: str
    table_excerpt: str
    evidence_ids: list[str] = field(default_factory=list)
    label: Label = Label.DERIVED


@dataclass
class ComparisonSummary:
    building_id: str
    source_id: str | None
    consultant: str | None
    scale: str | None
    rows_compared: int = 0
    conditions_compared: int = 0
    installed_compared: int = 0
    discrepancies: list[Discrepancy] = field(default_factory=list)
    unmatched_pdf_systems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _table_excerpt(s: SystemCondition) -> str:
    bits = [f"rated {s.condition}" + (f" ({s.condition_label})" if s.condition_label else "")]
    if s.installed is not None:
        bits.append(f"installed {s.installed}")
    if s.assessed_by:
        bits.append(s.assessed_by)
    return "simulated_building_systems: " + "; ".join(bits)


def compare_to_table(building_id: str) -> ComparisonSummary:
    """Compare the building's consultant report with simulated_building_systems."""
    report = load_report(building_id)
    if report is None:
        return ComparisonSummary(building_id, None, None, None, warnings=["no consultant report for this building"])
    summary = ComparisonSummary(building_id, report.source_id, report.consultant, report.scale.value)
    summary.warnings.extend(report.warnings)
    profile = get_building_profile(building_id)
    if profile is None:
        summary.warnings.append("building not in the system table")
        return summary
    table = {s.system: s for s in profile.systems}
    table_id = f"ev-{_slug(building_id)}"

    for row in report.rows:
        s = table.get(row.system)
        if s is None:
            summary.unmatched_pdf_systems.append(row.system)
            continue
        summary.rows_compared += 1
        table_ev = f"{table_id}-{_slug(row.system)}-system-table"
        base_ev = f"ev-{_slug(building_id)}-{_slug(row.system)}-consultant-pdf"

        mapped = map_rating(report.scale, row.native_rating)
        if mapped.comparable and mapped.condition is not None and s.condition is not None:
            summary.conditions_compared += 1
            if s.condition not in mapped.allowed_conditions():
                summary.discrepancies.append(
                    Discrepancy(
                        building_id=building_id,
                        system=row.system,
                        field="condition",
                        table_value=str(s.condition),
                        pdf_value=row.native_rating,
                        pdf_value_mapped=str(mapped.condition),
                        mapping_rule=mapped.rule,
                        source_id=report.source_id,
                        page=row.page,
                        pdf_excerpt=row_excerpt(row),
                        table_excerpt=_table_excerpt(s),
                        evidence_ids=[table_ev, f"{base_ev}-{_slug('RATING (' + report.scale.value + ')')}"],
                    )
                )

        pdf_year = derived_installed_year(report, row)
        if pdf_year is not None and s.installed is not None:
            summary.installed_compared += 1
            if abs(pdf_year - s.installed) > INSTALLED_TOLERANCE_YRS:
                derived = row.installed is None
                summary.discrepancies.append(
                    Discrepancy(
                        building_id=building_id,
                        system=row.system,
                        field="installed",
                        table_value=str(s.installed),
                        pdf_value=str(row.installed) if not derived else f"age {row.age_yrs} yrs",
                        pdf_value_mapped=str(pdf_year),
                        mapping_rule=(
                            "printed install year"
                            if not derived
                            else f"site-visit year {report.site_visit[:4] if report.site_visit else '?'} minus printed age"
                        ),
                        source_id=report.source_id,
                        page=row.page,
                        pdf_excerpt=row_excerpt(row),
                        table_excerpt=_table_excerpt(s),
                        evidence_ids=[
                            table_ev,
                            f"{base_ev}-{_slug('INSTALL_OR_LAST_REPLACED' if not derived else 'AGE_YRS')}",
                        ],
                    )
                )
    return summary


def buildings_with_reports() -> list[str]:
    from app.extraction.fca import list_reports, _FILENAME_RE

    ids = []
    for p in list_reports():
        m = _FILENAME_RE.match(p.name)
        if m:
            ids.append(m.group(1))
    return ids


__all__ = [
    "ComparisonSummary",
    "Discrepancy",
    "RatingScale",
    "buildings_with_reports",
    "compare_to_table",
    "consultant_evidence",
    "derived_installed_year",
    "load_report",
]
