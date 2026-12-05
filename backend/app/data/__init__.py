"""Read-only access to the organizers' schools data.

This package is the only backend code that opens schools.sqlite. Other lanes
should consume these functions rather than querying the database directly.
"""

from app.data.buildings import (
    get_building_profile,
    list_building_profiles,
    list_planning_profiles,
    planning_building_ids,
)
from app.data.commitments import CommitmentRow, CommitmentSummary, building_commitment_summary, list_commitments
from app.data.costs import CostOptionRow, get_cost_options
from app.data.db import DataUnavailableError, data_dir, db_path
from app.data.evidence import get_evidence_records
from app.data.minutes import list_public_concerns
from app.data.systems import system_groups

__all__ = [
    "DataUnavailableError",
    "data_dir",
    "db_path",
    "CommitmentRow",
    "CommitmentSummary",
    "CostOptionRow",
    "get_building_profile",
    "get_cost_options",
    "get_evidence_records",
    "building_commitment_summary",
    "list_building_profiles",
    "list_commitments",
    "list_public_concerns",
    "list_planning_profiles",
    "planning_building_ids",
    "system_groups",
]
