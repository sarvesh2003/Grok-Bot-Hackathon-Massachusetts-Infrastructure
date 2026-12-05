// Mirrors backend/app/contracts.py. Change both together (Person 3 coordinates).

export type Label = 'PUBLIC' | 'DERIVED' | 'SIMULATED'
export type SourceType =
  | 'system_table' | 'work_order' | 'consultant_pdf' | 'minutes_pdf' | 'buildbps_2015'
  | 'enrollment' | 'capital_plan' | 'energy' | 'cost_option'
export type OptionKind = 'repair' | 'renovate' | 'add_renovate' | 'replace'
export type CostLine = 'repair' | 'replacement'
export type ReviewStatus = 'proposed' | 'accepted' | 'rejected' | 'deferred' | 'escalated'
export type SolverStatus = 'optimal' | 'feasible' | 'infeasible' | 'error'
export type CostScenario = 'low' | 'mid' | 'high'

export const COST_RANGE: Record<CostScenario, number> = { low: 0.9, mid: 1.125, high: 1.35 }

// --- Building profiles -----------------------------------------------------

export interface SystemCondition {
  system: string
  system_group: string
  condition: number | null
  condition_label: string | null
  installed: number | null
  expected_life_yrs: number | null
  deficiency: string | null
  repair_cost_usd: number | null
  replacement_cost_usd: number | null
  urgency: string | null
  assessed_by: string | null
  label: Label
}

export interface TicketSignal {
  pattern: string
  trade: string
  count: number
  emergency_count: number
  first_opened: string | null
  last_opened: string | null
  example_ids: string[]
  label: Label
}

export interface BuildingProfile {
  building_id: string
  name: string
  neighborhood: string | null
  year_built: number | null
  total_gsf: number | null
  status: string | null
  enrollment_sy2026: number | null
  design_capacity: number | null
  utilization: number | null
  low_income_pct: number | null
  shares_enrollment_with: string[]
  buildbps_2015: Record<string, string | null>
  systems: SystemCondition[]
  ticket_signals: TicketSignal[]
  emergency_tickets_total: number
  labels: Record<string, Label>
  lat?: number | null   // requested from lane 1 (PUBLIC); optional until it lands
  lon?: number | null
}

// --- Evidence ----------------------------------------------------------------

export interface EvidenceRecord {
  id: string
  building_id: string
  system: string | null
  source_type: SourceType
  source_id: string
  page_or_key: string | null
  field: string | null
  value: string | null
  observed_date: string | null
  excerpt: string | null
  label: Label
}

export interface PublicConcern {
  id: string
  building_id: string | null
  text: string
  meeting_dates: string[]
  times_raised: number
  source_ids: string[]
  label: Label
}

export interface OverrideProposal {
  id: string
  building_id: string
  system: string
  field: string
  original: string | null
  proposed: string | null
  proposed_condition: number | null
  proposed_cost_line: CostLine | null
  evidence_ids: string[]
  reason: string
  uncertainty: string
  status: ReviewStatus
  reviewer: string | null
  review_reason: string | null
  reviewed_at: string | null
}

export interface PlanningSnapshot {
  id: string
  parent_id: string | null
  accepted_override_ids: string[]
  created_at: string
  note: string | null
}

// --- Planning ----------------------------------------------------------------

export interface SystemLine {
  system: string
  condition: number | null
  in_scope: boolean
  cost_line: CostLine
  cost_usd: number | null
  override_id: string | null
}

export interface InvestmentOption {
  building_id: string
  option: OptionKind
  scope_systems: string[]
  lines: SystemLine[]
  cost_low: number | null
  cost_mid: number | null
  cost_high: number | null
  cost_basis: string
  coverage_assumption: string
  provisional: boolean
  label: Label
}

export interface PortfolioRequest {
  snapshot_id: string
  budget_usd: number
  weights: Record<string, number>
  cost_scenario: CostScenario
  msba_rate: number
  forced: [string, OptionKind][]
  excluded: [string, OptionKind][]
}

export interface Selection {
  building_id: string
  option: OptionKind
  cost_usd: number
  benefit: number
  scope_systems: string[]
}

export interface PortfolioResult {
  id: string
  request: PortfolioRequest
  solver_status: SolverStatus
  selected: Selection[]
  deferred_building_ids: string[]
  spend_usd: number
  benefit: number
  needs_covered: number
  needs_deferred: number
  infeasible_reason: string | null
  calculation_ids: string[]
}

export interface ScopeChange {
  building_id: string
  system: string
  included_before: boolean
  included_after: boolean
  cost_line_before: CostLine
  cost_line_after: CostLine
  delta_line_usd: number
  delta_low_usd: number
  delta_mid_usd: number
  delta_high_usd: number
  override_id: string | null
}

export interface ScenarioComparison {
  base_id: string
  alt_id: string
  added: Selection[]
  removed: Selection[]
  scope_changes: ScopeChange[]
  cost_delta_usd: number
  benefit_delta: number
}

// --- Traceability and governance ---------------------------------------------

export interface CalculationRecord {
  id: string
  value: number | null
  unit: string
  formula: string
  inputs: Record<string, number | null>
  source_ids: string[]
  assumptions: string[]
  snapshot_id: string | null
  label: Label
  verified: boolean
}

export interface AuditEvent {
  id: string
  actor: string
  action: string
  target_id: string
  reason: string | null
  snapshot_id: string | null
  at: string
}

export interface DecisionRecord {
  id: string
  portfolio_id: string
  snapshot_id: string
  approved_by: string
  approved_at: string
  reason: string
  supersedes_id: string | null
}

export interface ReviewRequest {
  status: Extract<ReviewStatus, 'accepted' | 'rejected' | 'deferred'>  // backend REVIEW_OUTCOMES
  reviewer: string
  review_reason: string
}
