"""The three consultant rating scales and how each maps onto the 1-5 table scale.

Table scale (simulated_building_systems.CONDITION_1_TO_5):
1 Excellent, 2 Good, 3 Fair, 4 Poor, 5 Critical.

Every mapping is a labeled ASSUMPTION (DERIVED), shown with the value it came from.
A mapping returns None when the printed value can't be read: missing is never zero.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum


class RatingScale(str, Enum):
    NUMERIC_1_5 = "numeric_1_5"              # firm A: "1-5 scale: 1 Excellent ... 5 Critical"
    GOOD_FAIR_POOR_FAILED = "good_fair_poor_failed"  # firm B
    LIFE_REMAINING_PCT = "life_remaining_pct"  # firm C: percent of expected service life remaining
    UNKNOWN = "unknown"


CONDITION_LABELS: dict[int, str] = {1: "Excellent", 2: "Good", 3: "Fair", 4: "Poor", 5: "Critical"}

#: Firm B word -> table condition. "Good" could be 1 or 2 on the table scale; we map
#: it to 2 (the table's own word for 2) and say so.
WORD_TO_CONDITION: dict[str, int] = {"good": 2, "fair": 3, "poor": 4, "failed": 5}

#: Firm C percent of service life remaining -> table condition (lower bound inclusive).
#: Fixed in advance from the table scale's meaning; see `life_pct_rule()`. INDICATIVE ONLY:
#: service life remaining is an age measure, not an observed condition (an old system
#: can be in good shape), so firm C ratings are never compared as conditions. Firm C is
#: compared on installed year (site-visit year minus printed age) instead.
LIFE_PCT_BANDS: list[tuple[float, int]] = [(50.0, 2), (25.0, 3), (10.0, 4), (0.0, 5)]


@dataclass(frozen=True)
class MappedRating:
    native: str | None               # as printed
    condition: int | None            # 1-5, or None if unreadable / not mappable
    rule: str                        # plain-words mapping rule used
    exact: bool                      # False when the scale cannot distinguish table levels
    comparable: bool = True          # False: not a condition rating (firm C), never compared

    def allowed_conditions(self) -> set[int]:
        """Table conditions consistent with the printed rating ("Good" fits 1 or 2)."""
        if self.condition is None or not self.comparable:
            return set()
        if self.rule.startswith("Good->2") and self.native and self.native.strip().lower() == "good":
            return {1, 2}
        return {self.condition}


def detect_scale(scale_text: str | None) -> RatingScale:
    if not scale_text:
        return RatingScale.UNKNOWN
    text = scale_text.lower()
    if re.search(r"1\s*-\s*5", text):
        return RatingScale.NUMERIC_1_5
    if "failed" in text and "good" in text:
        return RatingScale.GOOD_FAIR_POOR_FAILED
    if "service life" in text and "percent" in text:
        return RatingScale.LIFE_REMAINING_PCT
    return RatingScale.UNKNOWN


def life_pct_rule() -> str:
    parts = []
    upper = None
    for lower, cond in LIFE_PCT_BANDS:
        rng = f">= {lower:g}%" if upper is None else f"{lower:g}-{upper:g}%"
        parts.append(f"{rng} -> {cond} {CONDITION_LABELS[cond]}")
        upper = lower
    return "life remaining " + "; ".join(parts)


def map_rating(scale: RatingScale, native: str | None) -> MappedRating:
    """Map one printed rating onto the 1-5 table scale."""

    if native is None or not native.strip():
        return MappedRating(native, None, "rating not printed", False)
    text = native.strip()

    if scale is RatingScale.NUMERIC_1_5:
        match = re.fullmatch(r"([1-5])(?:\.0+)?", text)
        if not match:
            return MappedRating(native, None, f"unreadable 1-5 rating {text!r}", False)
        return MappedRating(native, int(match.group(1)), "1-5 scale, same as the table", True)

    if scale is RatingScale.GOOD_FAIR_POOR_FAILED:
        cond = WORD_TO_CONDITION.get(text.lower())
        if cond is None:
            return MappedRating(native, None, f"unknown condition word {text!r}", False)
        return MappedRating(
            native,
            cond,
            "Good->2, Fair->3, Poor->4, Failed->5 (no 'Excellent' on this scale)",
            text.lower() != "good",
        )

    if scale is RatingScale.LIFE_REMAINING_PCT:
        if text.lower() in {"not present", "n/a"}:
            return MappedRating(native, None, "system not present: no service-life rating", False, False)
        match = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*%", text)
        if not match:
            return MappedRating(native, None, f"unreadable percent {text!r}", False, False)
        pct = float(match.group(1))
        rule = life_pct_rule() + " (indicative: service life, not observed condition)"
        for lower, cond in LIFE_PCT_BANDS:
            if pct >= lower:
                return MappedRating(native, cond, rule, False, False)
        return MappedRating(native, 5, rule, False, False)

    return MappedRating(native, None, "rating scale not recognised", False)
