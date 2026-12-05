"""Shared contracts for SchoolImpact+.

Owned by Lane 7. Every lane imports from here; nobody redefines these types locally.
Change by PR only, reviewed by Lane 7 and every lane the change touches.
See docs/SPEC.md sections 5 and 7.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class Label(str, Enum):
    """Where a value comes from. Shown in the UI on every number."""

    PUBLIC = "PUBLIC"        # real published data, as published
    DERIVED = "DERIVED"      # computed or joined from labeled inputs; inherits their labels
    SIMULATED = "SIMULATED"  # synthetic stand-in for owner-internal data


class SourceType(str, Enum):
    SYSTEM_TABLE = "system_table"        # simulated_building_systems
    WORK_ORDER = "work_order"            # simulated_work_orders
    CONSULTANT_PDF = "consultant_pdf"    # docs/SIMULATED_fca_reports
    MINUTES_PDF = "minutes_pdf"          # docs/SIMULATED_meeting_minutes
    BUILDBPS_2015 = "buildbps_2015"      # public_schools_buildbps_2015-16
    ENROLLMENT = "enrollment"            # DESE
    CAPITAL_PLAN = "capital_plan"        # public_capital_plan_fy24..fy27
    ENERGY = "energy"                    # BERDO / utility bills
    COST_OPTION = "cost_option"          # simulated_cost_options


class OptionKind(str, Enum):
    REPAIR = "repair"                # "Repair: Poor/Critical systems only"
    RENOVATE = "renovate"            # "Renovate in place"
    ADD_RENOVATE = "add_renovate"    # "Addition / renovation"
    REPLACE = "replace"              # "Replace (new building)"


class CostLine(str, Enum):
    REPAIR = "repair"            # REPAIR_COST_USD
    REPLACEMENT = "replacement"  # REPLACEMENT_COST_USD (only via an accepted override)


class ReviewStatus(str, Enum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    DEFERRED = "deferred"
    ESCALATED = "escalated"  # conflict a person must resolve (e.g. BLA roof)


class SolverStatus(str, Enum):
    OPTIMAL = "optimal"
    FEASIBLE = "feasible"
    INFEASIBLE = "infeasible"
    ERROR = "error"


class CostScenario(str, Enum):
    LOW = "low"
    MID = "mid"
    HIGH = "high"


# ---------------------------------------------------------------------------
# Constants (labeled assumptions; shown in the UI)
# ---------------------------------------------------------------------------

#: Multipliers applied to the sum of a building's cost lines. Reproduces the
#: organizers' repair-option figures (low = 0.9x, high = 1.35x) for all 141 buildings.
COST_RANGE: dict[CostScenario, float] = {
    CostScenario.LOW: 0.9,
    CostScenario.MID: 1.125,
    CostScenario.HIGH: 1.35,
}

#: Lowest system condition (1-5, 5 = Critical) each option is assumed to fix.
#: ASSUMPTION, not in the data. Shown in the UI as such.
COVERAGE: dict[OptionKind, int] = {
    OptionKind.REPAIR: 4,
    OptionKind.RENOVATE: 3,
    OptionKind.ADD_RENOVATE: 1,
    OptionKind.REPLACE: 1,
}

DEFAULT_BUDGET_USD: float = 900_000_000.0   # SIMULATED district context, FY2028-32
DEFAULT_MSBA_RATE: float = 0.0               # no MSBA money unless a scenario says so
MSBA_SCENARIO_RATE: float = 0.55             # SIMULATED assumption, scenario only
PLANNING_STATUS: str = "Occupied - school"   # buildings eligible for planning


# ---------------------------------------------------------------------------
# Building profiles (Person 1 produces; everyone reads)
# ---------------------------------------------------------------------------


class SystemCondition(BaseModel):
    """One row of simulated_building_systems, as published (already on a 1-5 scale)."""

    system: str
    system_group: str
    condition: Optional[int] = Field(default=None, ge=1, le=5)   # 5 = Critical
    condition_label: Optional[str] = None
    installed: Optional[int] = None
    expected_life_yrs: Optional[int] = None
    deficiency: Optional[str] = None
    repair_cost_usd: Optional[float] = None
    replacement_cost_usd: Optional[float] = None
    urgency: Optional[str] = None
    assessed_by: Optional[str] = None
    label: Label = Label.SIMULATED


class TicketSignal(BaseModel):
    """A repeated work-order pattern for one building (and system, where known)."""

    pattern: str                         # the DESCRIPTION text as published
    trade: str
    count: int
    emergency_count: int
    first_opened: Optional[str] = None
    last_opened: Optional[str] = None
    example_ids: list[str] = []
    label: Label = Label.SIMULATED


class BuildingProfile(BaseModel):
    building_id: str
    name: str
    neighborhood: Optional[str] = None
    year_built: Optional[int] = None
    total_gsf: Optional[float] = None
    status: Optional[str] = None                 # SIMULATED building status
    enrollment_sy2026: Optional[int] = None      # PUBLIC (DESE)
    design_capacity: Optional[int] = None        # SIMULATED
    utilization: Optional[float] = None          # DERIVED: enrollment / capacity
    low_income_pct: Optional[float] = None       # PUBLIC (DESE)
    shares_enrollment_with: list[str] = []       # e.g. BPS-123 and BPS-126 share 719
    buildbps_2015: dict[str, Optional[str]] = {} # PUBLIC: selected BuildBPS ratings
    systems: list[SystemCondition] = []
    ticket_signals: list[TicketSignal] = []
    emergency_tickets_total: int = 0
    labels: dict[str, Label] = {}                # field name -> label
    lat: Optional[float] = None                  # PUBLIC: building latitude (derived_school_buildings LAT)
    lon: Optional[float] = None                  # PUBLIC: building longitude (derived_school_buildings LON)


# ---------------------------------------------------------------------------
# Evidence
# ---------------------------------------------------------------------------


class EvidenceRecord(BaseModel):
    """One cited fact from one source. Original values are never edited."""

    id: str
    building_id: str
    system: Optional[str] = None
    source_type: SourceType
    source_id: str                     # file name, table name, or work order ID
    page_or_key: Optional[str] = None  # PDF page number or row key
    field: Optional[str] = None        # e.g. "CONDITION_1_TO_5", "INSTALL_OR_LAST_REPLACED"
    value: Optional[str] = None        # as published; None if missing (never 0)
    observed_date: Optional[str] = None
    excerpt: Optional[str] = None      # short quote for citation display
    label: Label


class PublicConcern(BaseModel):
    """A question or complaint raised in meeting minutes."""

    id: str
    building_id: Optional[str] = None  # None if not tied to one building
    text: str
    meeting_dates: list[str]           # every meeting it was raised at
    times_raised: int
    source_ids: list[str]
    label: Label = Label.SIMULATED


class OverrideProposal(BaseModel):
    """A proposed correction to a planning input. Only a person can accept it."""

    id: str
    building_id: str
    system: str
    field: str                          # e.g. "condition", "cost_line"
    original: Optional[str] = None
    proposed: Optional[str] = None
    proposed_condition: Optional[int] = Field(default=None, ge=1, le=5)
    proposed_cost_line: Optional[CostLine] = None
    evidence_ids: list[str]
    reason: str
    uncertainty: str                    # plain words: what we don't know
    status: ReviewStatus = ReviewStatus.PROPOSED
    reviewer: Optional[str] = None
    review_reason: Optional[str] = None
    reviewed_at: Optional[datetime] = None


class PlanningSnapshot(BaseModel):
    """A versioned set of planning inputs: originals plus accepted overrides."""

    id: str
    parent_id: Optional[str] = None
    accepted_override_ids: list[str] = []
    created_at: datetime
    note: Optional[str] = None


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------


class SystemLine(BaseModel):
    """One system's contribution to a building option."""

    system: str
    condition: Optional[int] = Field(default=None, ge=1, le=5)
    in_scope: bool
    cost_line: CostLine
    cost_usd: Optional[float] = None    # unmultiplied line item
    override_id: Optional[str] = None   # set when an accepted override changed this line


class InvestmentOption(BaseModel):
    building_id: str
    option: OptionKind
    scope_systems: list[str]            # systems this option is assumed to fix
    lines: list[SystemLine] = []        # repair option: built bottom-up
    cost_low: Optional[float] = None
    cost_mid: Optional[float] = None
    cost_high: Optional[float] = None
    cost_basis: str                     # how the cost was built, in plain words
    coverage_assumption: str            # from COVERAGE, in plain words
    provisional: bool = False           # True = cost unknown; excluded from optimization
    label: Label = Label.SIMULATED


class PortfolioRequest(BaseModel):
    snapshot_id: str
    budget_usd: float = DEFAULT_BUDGET_USD
    weights: dict[str, float]           # visible policy weights
    cost_scenario: CostScenario = CostScenario.MID
    msba_rate: float = DEFAULT_MSBA_RATE
    forced: list[tuple[str, OptionKind]] = []    # (building_id, option) that must be selected
    excluded: list[tuple[str, OptionKind]] = []


class Selection(BaseModel):
    building_id: str
    option: OptionKind
    cost_usd: float
    benefit: float
    scope_systems: list[str]


class PortfolioResult(BaseModel):
    id: str
    request: PortfolioRequest
    solver_status: SolverStatus
    selected: list[Selection]
    deferred_building_ids: list[str]
    spend_usd: float
    benefit: float
    needs_covered: int
    needs_deferred: int
    infeasible_reason: Optional[str] = None
    calculation_ids: list[str] = []


class ScopeChange(BaseModel):
    """A change inside a building funded in both plans (the 'Scope Changed' callout)."""

    building_id: str
    system: str
    included_before: bool
    included_after: bool
    cost_line_before: CostLine
    cost_line_after: CostLine
    delta_line_usd: float               # unmultiplied, e.g. 3_904_000 for the TechBoston boiler
    delta_low_usd: float
    delta_mid_usd: float
    delta_high_usd: float
    override_id: Optional[str] = None   # must be set for any callout the UI shows


class ScenarioComparison(BaseModel):
    base_id: str
    alt_id: str
    added: list[Selection]
    removed: list[Selection]
    scope_changes: list[ScopeChange]    # never omit: see docs/SPEC.md 5E
    cost_delta_usd: float
    benefit_delta: float


# ---------------------------------------------------------------------------
# Traceability and governance
# ---------------------------------------------------------------------------


class CalculationRecord(BaseModel):
    id: str
    value: Optional[float] = None
    unit: str
    formula: str
    inputs: dict[str, Optional[float]]
    source_ids: list[str]
    assumptions: list[str]
    snapshot_id: Optional[str] = None
    label: Label = Label.DERIVED
    verified: bool = False              # numerical check passed (not empirical validation)


class AuditEvent(BaseModel):
    id: str
    actor: str                          # a person's name, or "agent" / "system"
    action: str                         # e.g. "override.accept", "plan.approve", "tool.call"
    target_id: str
    reason: Optional[str] = None
    snapshot_id: Optional[str] = None
    at: datetime


class DecisionRecord(BaseModel):
    """Final plan approval. Created only by an explicit staff action in the UI."""

    id: str
    portfolio_id: str
    snapshot_id: str
    approved_by: str
    approved_at: datetime
    reason: str
    supersedes_id: Optional[str] = None


# ---------------------------------------------------------------------------
# Data quality and existing commitments (Person 1)
# ---------------------------------------------------------------------------


class DataQualityFlag(BaseModel):
    """A missing, stale or unjoinable value. Surfaced, never filled."""

    id: str
    building_id: Optional[str] = None   # None = district-level
    system: Optional[str] = None
    kind: str                           # "missing" | "stale" | "join"
    field: str                          # source column or table, e.g. "ENROLLMENT_SY2026"
    detail: str                         # plain words, values quoted from the data
    source_ids: list[str] = []
    label: Label = Label.DERIVED


class ExistingCommitment(BaseModel):
    """One row of the latest capital plan (FY27), attributed to buildings."""

    id: str
    fiscal_year: str
    project_number: Optional[str] = None
    project_title: str
    location: Optional[str] = None
    publish_status: Optional[str] = None
    total_budget_usd: Optional[float] = None   # as published; a program total if budget_is_program_total
    budget_is_program_total: bool               # one program budget repeated per school row: never sum per building
    program_row_count: int
    building_ids: list[str] = []
    candidate_building_ids: list[str] = []
    match_method: str                           # coordinates | coordinates+name | ambiguous | district_wide | unmatched
    match_distance_m: Optional[float] = None
    source_id: str
    page_or_key: str
    label: Label = Label.PUBLIC
    match_label: Label = Label.DERIVED
