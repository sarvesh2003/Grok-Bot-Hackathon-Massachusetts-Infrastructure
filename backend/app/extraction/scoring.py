"""Score consultant-PDF extraction against simulated_building_systems, by firm.

The system table is the answer key except where the documents genuinely conflict
with it; those rows are counted as disagreements and listed one by one (never
silently dropped), so a reviewer can see which misses are extraction errors and
which are real document conflicts.

Definitions (per firm):
- rows: system rows extracted vs expected (18 per report). Row recall = matched / expected.
- condition precision = agreeing / compared; condition recall = agreeing / expected rows.
  Only scales that are condition ratings are compared (firm C's % service life is not).
- installed agreement = printed (A) or derived (C: visit year - age) install year within
  INSTALLED_TOLERANCE_YRS of the table.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from app.data import get_building_profile
from app.extraction.evidence import (
    INSTALLED_TOLERANCE_YRS,
    buildings_with_reports,
    derived_installed_year,
    load_report,
)
from app.extraction.scales import map_rating

ROWS_PER_REPORT = 18


@dataclass
class FirmScore:
    consultant: str
    firm_name: str | None
    scale: str
    reports: int = 0
    rows_expected: int = 0
    rows_extracted: int = 0
    rows_matched: int = 0
    conditions_compared: int = 0
    conditions_agree: int = 0
    conditions_within_one: int = 0
    installed_compared: int = 0
    installed_agree: int = 0
    condition_comparable: bool = True
    disagreements: list[dict] = field(default_factory=list)

    @property
    def row_recall(self) -> float | None:
        return self.rows_matched / self.rows_expected if self.rows_expected else None

    @property
    def condition_precision(self) -> float | None:
        return self.conditions_agree / self.conditions_compared if self.conditions_compared else None

    @property
    def condition_recall(self) -> float | None:
        if not self.condition_comparable or not self.rows_expected:
            return None
        return self.conditions_agree / self.rows_expected

    @property
    def installed_agreement(self) -> float | None:
        return self.installed_agree / self.installed_compared if self.installed_compared else None

    def to_dict(self) -> dict:
        d = asdict(self)
        d.update(
            row_recall=self.row_recall,
            condition_precision=self.condition_precision,
            condition_recall=self.condition_recall,
            installed_agreement=self.installed_agreement,
        )
        return d


def score_extraction() -> dict[str, FirmScore]:
    scores: dict[str, FirmScore] = {}
    for building_id in buildings_with_reports():
        report = load_report(building_id)
        if report is None:
            continue
        sc = scores.setdefault(report.consultant, FirmScore(report.consultant, report.firm_name, report.scale.value))
        sc.reports += 1
        sc.rows_expected += ROWS_PER_REPORT
        sc.rows_extracted += len(report.rows)
        profile = get_building_profile(building_id)
        table = {s.system: s for s in profile.systems} if profile else {}
        for row in report.rows:
            s = table.get(row.system)
            if s is None:
                sc.disagreements.append({"building_id": building_id, "system": row.system, "field": "system", "reason": "system name not in table"})
                continue
            sc.rows_matched += 1
            mapped = map_rating(report.scale, row.native_rating)
            if not mapped.comparable:
                sc.condition_comparable = False
            elif mapped.condition is not None and s.condition is not None:
                sc.conditions_compared += 1
                if s.condition in mapped.allowed_conditions():
                    sc.conditions_agree += 1
                else:
                    sc.disagreements.append({
                        "building_id": building_id, "system": row.system, "field": "condition",
                        "table": s.condition, "pdf": row.native_rating, "pdf_mapped": mapped.condition,
                        "source_id": report.source_id, "page": row.page,
                    })
                if abs(s.condition - mapped.condition) <= 1:
                    sc.conditions_within_one += 1
            year = derived_installed_year(report, row)
            if year is not None and s.installed is not None:
                sc.installed_compared += 1
                if abs(year - s.installed) <= INSTALLED_TOLERANCE_YRS:
                    sc.installed_agree += 1
                else:
                    sc.disagreements.append({
                        "building_id": building_id, "system": row.system, "field": "installed",
                        "table": s.installed, "pdf": year, "source_id": report.source_id, "page": row.page,
                    })
    return dict(sorted(scores.items()))
