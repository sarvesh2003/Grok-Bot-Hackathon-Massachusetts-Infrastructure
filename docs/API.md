# API contract (v1)

All responses use the types in `backend/app/contracts.py`. Fixtures for every response are in `fixtures/` (see `fixtures/README.md`). Paths are fixed; add fields only through a contracts PR.

**App shell:** `backend/app/api/main.py` (Person 1) creates the FastAPI app and includes three routers. Each owner edits only their router file.

| Router file | Owner |
|---|---|
| `backend/app/api/routes_data.py` | Person 1 (Akshay) |
| `backend/app/api/routes_plan.py` | Person 2 (Harshul) |
| `backend/app/api/routes_agent.py` | Person 3 (Sarvesh) |

Errors: JSON `{"detail": "..."}` with a 4xx/5xx code. Never return a fixture in place of a failed live call.

## Person 1: data, evidence, governance

| Method | Path | Body | Returns | Fixture |
|---|---|---|---|---|
| GET | `/api/buildings` | | `list[BuildingProfile]` (no `systems` / `ticket_signals`) | `building_profiles.json` |
| GET | `/api/buildings/{building_id}` | | `BuildingProfile` | `building_profiles.json` |
| GET | `/api/concerns` | | `list[PublicConcern]` | `public_concerns.json` |
| GET | `/api/evidence?building_id=&system=` | | `list[EvidenceRecord]` | `evidence_techboston.json` |
| GET | `/api/conflicts?building_id=` | | `list[OverrideProposal]` (status `proposed` or `escalated`) | `override_proposal_techboston.json` |
| GET | `/api/data_quality?building_id=` | | `list[DataQualityFlag]` | `data_quality_BPS-123.json` |
| GET | `/api/commitments?building_id=` | | `list[ExistingCommitment]` (FY27; program budgets flagged, never summed per building) | `existing_commitments_fy27.json` |
| POST | `/api/overrides/{id}/review` | `{status, reviewer, review_reason}` | `OverrideProposal` | `override_accepted_techboston.json` |
| GET | `/api/snapshots` | | `list[PlanningSnapshot]` | `snapshots.json` |
| POST | `/api/snapshots` | `{parent_id}` (takes all currently accepted overrides) | `PlanningSnapshot` | `snapshots.json` |
| POST | `/api/decisions` | `{portfolio_id, snapshot_id, approved_by, reason}` | `DecisionRecord` | |
| GET | `/api/audit?target_id=` | | `list[AuditEvent]` | |
| GET | `/api/export/{portfolio_id}.csv` | | CSV | |

`/review` and `/decisions` are called **only by the UI** after an explicit staff click. The agent and MCP never get these.

## Person 2: planning

| Method | Path | Body | Returns | Fixture |
|---|---|---|---|---|
| GET | `/api/options?snapshot_id=&building_id=` | | `list[InvestmentOption]` | `investment_options_BPS-124_raw.json`, `..._corrected.json` |
| POST | `/api/portfolio` | `PortfolioRequest` | `PortfolioResult` | `portfolio_result_illustrative.json` |
| POST | `/api/compare` | `{base_id, alt_id}` (portfolio IDs) | `ScenarioComparison` (always with `scope_changes`) | `scenario_comparison_techboston.json` |
| POST | `/api/counterfactual` | `{portfolio_id, forced: [[building_id, option]]}` | `{result: PortfolioResult, comparison: ScenarioComparison}` | |
| POST | `/api/stress` | `{portfolio_id, cost_scenario: "high", msba_rate: 0}` | `{result: PortfolioResult, comparison: ScenarioComparison, shortfall_usd}` | |
| GET | `/api/calculations/{id}` | | `CalculationRecord` | `calculation_record_techboston_delta.json` |

## Person 3: agent

| Method | Path | Body | Returns |
|---|---|---|---|
| POST | `/api/agent/investigate` | `{question, building_id?, concern_id?, snapshot_id?}` | `{run_id, proposals: list[OverrideProposal], findings: list[EvidenceRecord], status}` |
| POST | `/api/agent/draft` | `{kind: "family" \| "committee", concern_id?, portfolio_id?}` | `{run_id, text, citations: list[EvidenceRecord], numbers_checked: bool, abstained: bool}` |
| GET | `/api/agent/runs/{run_id}` | | `{run_id, mode: "grok_bot" \| "grok_api" \| "manual", steps: [{tool, input, output_summary, ms}], status}` |
| GET | `/api/eval` | | `{suites: [{name, passed, total, failures: [...]}], measured_at}` |
| POST | `/api/mcp` | MCP Streamable HTTP (JSON-RPC), `Authorization: Bearer $MCP_TOKEN` | Tools wrap the endpoints above read-only plus `propose_override`; each result says `mode: LIVE` or `MOCK` (fixture, only while an endpoint is not implemented) |
| GET | `/api/agent/proposals?building_id=` | | `list[OverrideProposal]` created by the agent (always `proposed`) |

`mode` must say truthfully whether the run used Grok Bot, the Grok API fallback, or a manual path. Agent response shapes go into `contracts.py` once Person 3 freezes them.

## Hosting

The backend runs locally for development. For Grok Bot connectivity it deploys as a second service (`backend`) in the Railway project that hosts the tracker. At startup it downloads `schools.sqlite` from the public Grokathon repo into the volume if missing; the data is never committed here.
