"""Deterministic evidence signals and conflict detection."""

from app.evidence.conflicts import find_conflicts, sync_conflicts
from app.evidence.signals import PatternSignal, attribute_system, building_specific_signals, template_of

__all__ = [
    "PatternSignal",
    "attribute_system",
    "building_specific_signals",
    "find_conflicts",
    "sync_conflicts",
    "template_of",
]
