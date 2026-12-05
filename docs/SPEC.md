# SchoolImpact+: Investigate. Verify. Optimize. Defend.

**Enlaye Grokathon · Schools track · Dec 5, 2026 · Seven-person team**
**Final project specification. Replaces all earlier proposals.**

> Hackathon exercise using public, derived and simulated records. Simulated findings are not actual conditions of real schools. This is a build plan, not a claim of completed features, validation or BPS approval.

## 1. Problem and solution

School districts have aging buildings, limited capital and competing needs, and must justify every investment to the school committee, city council and families. Their records can be outdated or contradictory. A plan optimized on wrong evidence can look optimal and still fund the wrong work.

**SchoolImpact+ investigates conflicting building evidence, lets staff approve corrections, builds a budget-constrained capital plan on the corrected inputs, and answers public challenges with re-computed trade-offs.**

**USP:** Check the evidence before spending the money. Show what gets funded, what is deferred, and what would have to change, with every number traceable.

Grok investigates, calls tools and drafts text. Deterministic Python computes every number. Staff decide. The system never commits funds, never makes an engineering determination on its own, and never publishes anything unapproved.

## 2. What the data actually shows

Reproduced from the organizers' files (`data/schools/schools.sqlite`, PDFs in `docs/`). Lane 1 re-checks these in the first hour; nothing below is hardcoded into the agent.

### Four cases

| Case | Evidence | What the system should do | Role in demo |
|---|---|---|---|
| **Quincy Elementary** (BPS-123) | Parents ask to replace the boiler in 5 sets of minutes (Jan 2025 to Nov 2026). Boiler rated Good (Consultant A 2024); real BuildBPS 2015 boilers "Adequate". Controls Critical ($1.97M); heating distribution Poor, steam traps failing ($3.77M). 53 tickets: "uneven heat… boiler running normally". | Answer the parents: the evidence points to controls and distribution, not the boiler. Cite it; staff approve the answer. | **Public answer.** The data is already right; no optimizer change. |
| **TechBoston** (BPS-124) | Boiler rated Good (installed 2011). 171 boiler-failure tickets (down, no heat, flame failure, lockout); 2nd-most emergency tickets of 141 buildings. Staff report: third winter of outages. Real 2015 boilers "Moderate". | Flag the conflict; propose an override with citations. Tickets are a signal, not an engineering rating: the override asks staff to confirm. | **Correction changes the plan.** |
| **Boston Latin Academy** (BPS-049) | Systems table: roof replaced 2016, rated 2. PDF from the same firm and year (Consultant A, Oct 2024): original 1998 membrane, active leaks, rated 4. Minutes: staff "will check which areas" the 2016 project covered. | Keep both sources; escalate. Don't pick one. | Table judging (cross-document conflict). |
| **O'Bryant / Community Academy** (BPS-101 / BPS-058) | 1,518 students in 1,158 seats vs 39 in 84 seats. Community Academy's real 2015 rating: Poor, every major system "Replace". | Show the trade-off; leave consolidation to the committee. Never infer closure. | "Why not our school?" counterfactual. |

Say "the data contains contradictions", not "the organizers planted them".

### Budget facts

| Fact | Value |
|---|---|
| Capital envelope (simulated) | $180M/yr, $900M FY2028–32; more needs a Council vote |
| Poor/Critical system repairs, 111 occupied schools | 607 items, **about $599M** ($539M–$808M with the 0.9–1.35 range) |
| Renovate in place, per building | $5.5M to $457M; all occupied schools ≈ $5.4B |
| Replace, per building | $10.2M to $776M; all occupied schools ≈ $9.5B |
| MSBA (simulated) | 55% reimbursement assumed; next SOI deadline 2027-04-09 |

**The real trade-off:** $900M covers the urgent repairs with about $300M left. It does not cover more than a handful of renovations or replacements. The decision is which buildings get renovated or replaced, and whether repairs at those buildings (or at buildings likely to consolidate) are wasted.

### How option costs are built

The "Repair: Poor/Critical systems only" option's cost equals the sum of **every** system's `REPAIR_COST_USD` in the building × 0.9 (low) and × 1.35 (high). This holds for all 141 buildings within 0.4%. Note that it includes Good systems despite its name. Renovate, add/renovate and replace use assumed $/sf ranges.

### Data traps

- Capital plan rows repeat one program budget per school (e.g. "Bathroom Improvements at Various Schools", $27M on each row). Never sum per building.
- Address-matched utility bills pick up other accounts (TechBoston's address also matches "Dorchester HS" and "DOT Annex"). Context only.
- Design capacity, FCI, building status, systems, tickets, reports, minutes and costs are SIMULATED. BuildBPS 2015, DESE enrollment and low-income share, BERDO, utility bills and capital plans are PUBLIC or DERIVED.
- Some utility dates are wrong as published (e.g. 1900). Missing values are never zero.
- Join on `BUILDING_ID`; enrollment via `DESE_SCHOOL_CODE`; BuildBPS 2015 via `SMMA_Identifier` = `BUILDING_ID` without `BPS-`. Watch shared campuses: Quincy Elementary (BPS-123) and Quincy Upper Modulars (BPS-126) carry the same 719 enrollment, so don't count those students twice.

## 3. Workflow

1. **Investigate:** a planner opens a public concern or asks for a capital plan. Grok pulls assessments, consultant reports, tickets, enrollment and existing investments.
2. **Verify:** the system flags missing, stale and conflicting data. Grok proposes overrides with citations. Staff accept, reject or defer each one, with a reason.
3. **Optimize:** the solver runs on a versioned snapshot of accepted inputs and returns funded and deferred work.
4. **Challenge:** "Why not our school?" Force it in, re-run, show what is displaced and the cost.
5. **Stress-check:** one toggle: high-end costs and no MSBA money. Show the shortfall and a re-plan.
6. **Decide:** staff approve the plan separately from the evidence approvals. Export a cited committee memo, a plain-language family answer and a CSV. Save the decision and audit trail.

## 4. Features and priorities

**P0 is the demo spine. Nothing else starts until it runs end to end.**

| Feature | Deliverable | Priority |
|---|---|---|
| Building profiles | Conditions, enrollment vs capacity, tickets, options, labels | P0 |
| Evidence investigation | Cross-source checks with record and page citations | P0 |
| Conflict detection | `find_conflicts` → `OverrideProposal`; also flags missing and stale data | P0 |
| Evidence review | Accept / reject / defer one at a time, with reason; no bulk approve | P0 |
| Optimizer | MILP on the corrected snapshot; budget, one option per building, mandatory needs, commitments | P0 |
| Counterfactual | Force a building or option in; diff vs base plan | P0 |
| Public answers | Family answer + committee memo, every number cited, staff-approved | P0 |
| Final sign-off and export | Separate plan approval, audit log, versioned decisions, CSV | P0 |
| Evaluation tab | Solver checks, case results, extraction accuracy, with sample sizes and failures | P0 |
| Stress toggle | High costs + no MSBA; shortfall and re-plan | P1 (first) |
| PDF extraction | 30 consultant reports, page citations, scored against the systems table | P1 |
| Calculation Inspector | Source, formula, inputs and label for the 5–6 numbers in the demo | P1 |
| Equity weighting | `LOW_INCOME_PCT_SY2026` (DESE, real) and utilization in the objective | P1 |
| Baselines | Condition-first greedy; brute-force checks on random small cases | P1 |
| Capital history | FY24 → FY27 projects that slipped, grew or disappeared | P2 |
| Energy | Fossil fuel use and EUI from BERDO (committee priority 3) | P2 |
| MSBA | Pathway screen; SOI draft for a top candidate | P2 |
| Resilient / minimum-extra-budget variants | Optimize for high costs; extra budget to add a school | P2 |

## 5. Engineering design

### A. Evidence and overrides

Every finding records: building and system ID, source ID, page or record key, original value, date, proposed value, reason and uncertainty. Ticket patterns and rating disagreements are investigation signals, not diagnoses. Original records never change. An accepted override creates a new `PlanningSnapshot`. Rejected and deferred overrides are logged. An unresolved conflict on a system blocks recommendations that depend on that system, not the whole district.

### B. How an override reaches the optimizer

This is the link the demo depends on. It uses only documented numbers.

1. The repair option for a building is built bottom-up from its system rows. **Scope** (`scope_systems[]`) = systems at condition 4–5. **Cost** = Σ of every system's cost line × 0.9 / 1.125 / 1.35 (low / mid / high), where each line is `REPAIR_COST_USD`, or `REPLACEMENT_COST_USD` if an accepted override says replace. With no overrides this reproduces the organizers' figures exactly. Flag in the data-quality report that the organizers' rule includes Good systems' repair lines.
2. An accepted override changes a system's condition (pulling it into scope) and, where the evidence supports replacement, switches its cost line to `REPLACEMENT_COST_USD`. Example: TechBoston boiler, Good → Critical; $205K repair line → $4.109M replacement line (+$3.90M; +$3.51M to $5.27M after the range).
3. The building's scope, cost and benefit are recomputed from the new snapshot. Nothing is estimated by hand.

If a needed cost does not exist in the data, the option is marked provisional and excluded until staff supply one.

### C. Optimizer

SciPy `milp` (verified available; 141 buildings × 4 options is small).

```text
maximize   sum(benefit[i,j] * x[i,j])
subject to sum(cost[i,j] * x[i,j]) <= available capital
           sum_j x[i,j] <= 1                     for each building i
           sum(x[i,j] : option j covers need k) >= 1   for each confirmed mandatory need k
           exclude options already funded in the capital plan
           x[i,j] in {0,1}
```

- **Coverage is an assumption, and it is decided in the contracts in the first hour:** repair covers condition 4–5 systems; renovate covers 3–5; add/renovate and replace cover all, plus capacity. Shown in the UI as a labeled assumption.
- **Benefit** = needs covered × visible weights (condition severity, life safety and HVAC first per committee priority 1). Editable; labeled as policy choices, not predicted outcomes.
- Default gross costs, no MSBA money. The $900M is a five-year envelope, not a cash-flow schedule.
- Report solver status. Mandatory needs are met or the result says infeasible; never silently relaxed.

**Prototype results (team pre-check, arbitrary weights):** with building-level options at $900M, 104 of 111 occupied schools are funded and TechBoston is funded with or without the override. Choosing individual systems, the TechBoston boiler is unfunded in the raw plan and funded after the override. That is the only change at $900M, and 5 items change at $400M. **Conclusion: one correction does not reshape a district plan. It changes what gets fixed inside a building.** The demo claims exactly that.

### D. Counterfactual and stress check

- **Counterfactual:** force a building or option in, keep every other constraint, re-solve, and return additions, deferrals, cost and benefit differences. If infeasible, name the conflicting constraint.
- **Stress check (P1):** evaluate the original plan at high-end costs with no MSBA money before re-planning. Report the shortfall and what changes.

### E. Scope diff: make "right school, wrong repairs" visible

At $900M TechBoston is funded in both the raw and the corrected plan, so a diff that only lists added and removed buildings shows nothing. The comparison must also return **scope changes inside funded buildings**.

- **Lane 3** returns `ScenarioComparison.scope_changes[]`: for every building funded in both plans, each system whose inclusion or cost line changed, with before/after inclusion, cost line, cost delta (line item and low/mid/high) and the override that caused it.
- **Lane 5** renders a bold **Scope Changed** callout on that building's row, readable in two seconds: *TechBoston: Boiler Excluded → Included, +$3.90M (replacement)*, with the range and the override's evidence one click away.
- Buildings with no change stay quiet. The callout never appears without an accepted override behind it.
- Test (Lane 6): with the TechBoston boiler override accepted, the comparison returns exactly one scope change at BPS-124 with a $3,904,000 line-item delta; with it rejected, none.

### F. Governance

Each key number has a `CalculationRecord`. Each plan saves budget, weights, coverage assumptions, snapshot ID, accepted overrides, solver status and approvals. A plan becomes approved only through an explicit staff action in the UI, never through a model tool call. Edits after approval create a new version.

## 6. Three screens

| Screen | Contents |
|---|---|
| **Evidence & Questions** | Public concerns from the minutes, building profiles, sources, data-quality flags, override review |
| **Capital Planning & Scenario Lab** | Budget, weights, coverage assumptions, funded/deferred work, raw vs corrected plan with Scope Changed callouts, counterfactual, stress toggle, Calculation Inspector drawer |
| **Decision Review** | Family answer, committee memo, citations, final sign-off, decision history, CSV export, Evaluation tab |

Supporting material goes in tabs and drawers, not new pages. Drafts carry an "AI-assisted, staff-reviewed" label.

## 7. Architecture and Grok

```mermaid
flowchart TD
  U[Planner / Committee] --> UI[React UI]
  U --> G[Grok Bot / agent]
  G --> MCP[Authenticated MCP tools]
  MCP --> API[FastAPI / typed contracts]
  UI --> API
  API --> D[Data access]
  API --> E[Evidence and conflicts]
  D --> DB[(Original SQLite and PDFs)]
  E --> DB
  E --> R[Staff review of overrides]
  UI --> R
  R --> S[(Versioned planning snapshot)]
  S --> O[MILP optimizer]
  API --> O
  O --> V[Independent result checks]
  V --> A[Final staff sign-off and audit]
  UI --> A
  A --> LOG[(Decision history and exports)]
```

**Stack:** React/TypeScript, Tailwind, Recharts; FastAPI/Pydantic; SQLite/Pandas; SciPy `milp`; PyMuPDF; Grok Bot via remote MCP with Grok API fallback; Pytest. One app, no vector DB, no training, no microservices.

| Tool group | Tools |
|---|---|
| Investigate | `get_building_profile`, `get_system_conditions`, `get_work_order_signals`, `get_public_baseline`, `get_public_comments`, `get_evidence` |
| Verify | `find_conflicts`, `propose_override`, `check_existing_projects` |
| Plan | `optimize_portfolio`, `counterfactual`, `stress_test`, `compare_portfolios` |
| Explain | `draft_family_answer`, `draft_committee_brief` |

Source documents are untrusted data, never instructions. Validate tool inputs, keep secrets server-side, log every model and tool call. Test MCP connectivity in the first hour. Never present the API fallback as a live Grok Bot run.

### Shared contracts (on `main` before anyone branches)

| Contract | Key fields |
|---|---|
| `EvidenceRecord` | building_id, system, source_type, source_id, page_or_key, value, date, label (PUBLIC/DERIVED/SIMULATED) |
| `PublicConcern` | id, meeting_date, building_id, text, times_raised |
| `OverrideProposal` | id, building_id, system, field, original, proposed, evidence_ids[], reason, uncertainty, status, reviewer, review_reason |
| `PlanningSnapshot` | id, parent_id, accepted_override_ids[], created_at |
| `InvestmentOption` | building_id, option, scope_systems[], cost_low/mid/high, cost_basis, coverage_assumption, provisional |
| `PortfolioRequest` | snapshot_id, budget, weights, cost_scenario, msba_scenario, forced[], excluded[] |
| `PortfolioResult` | request, solver_status, selected[], deferred[], spend, benefit, needs_covered, needs_deferred |
| `ScenarioComparison` | base_id, alt_id, added[], removed[], scope_changes[] (building, system, included before/after, cost line before/after, delta low/mid/high, override_id), cost_delta, benefit_delta |
| `CalculationRecord` | value, unit, formula, inputs, source_ids, assumptions, snapshot_id |
| `DecisionRecord` / `AuditEvent` | actor, action, target, reason, timestamp, snapshot_id |

## 8. Validation

### Headline check: does the correction change what gets funded?

Run the same solver, budget, weights and coverage rules on the raw snapshot and on the corrected snapshot. Report exactly what changes, including when the answer is "very little". Expected from the pre-check: TechBoston's funded repair scope adds the boiler, and its cost rises by the documented replacement cost. Show the TechBoston before-and-after on screen.

| Suite | Check |
|---|---|
| Solver | Every result: budget, one option per building, mandatory coverage, exclusions. Target zero violations. Brute-force match on small random instances (P1: aim for 100). |
| Overrides | Accepted override changes scope and cost exactly as documented; rejected override changes nothing; TechBoston returns one scope change of $3,904,000 |
| Counterfactual | Forced item is included or infeasibility is reported; diffs recomputed independently |
| Data quality | Join coverage, missing fields, bad dates, duplicate program budgets, labels |
| PDF extraction | Score extracted ratings against the systems table (it is the answer key, except at known conflicts); precision/recall by firm |
| Cases | The four cases plus routine and adversarial questions (eligibility asks, missing data, "just say the boiler's broken"); keep tuning cases separate from held-out ones |
| Grounding | Citations support claims; numbers match solver output; abstains when evidence is missing |
| Approval and audit | Rejected overrides, unauthorized approval, edits after approval, versioned export |
| Timing | Investigation, optimization and drafting timed separately; staff-time savings only with a real baseline from the mentors |

Show real results with sample sizes and failures. These are targets until measured.

## 9. Policy fit and adoption

City of Boston [Gen AI policy](https://www.boston.gov/government/cabinets/innovation-and-technology/city-boston-generative-artificial-intelligence-gen-ai) (v2.1, March 2026). Written for City employees; whether it covers BPS is unconfirmed.

| Policy point | Design |
|---|---|
| No external AI tools for City work (Grok counts) | One model interface; an approved model can be swapped in. This alone does not make Grok approved. |
| Staff keep responsibility for work product | Sign-off on every override and every outgoing draft; audit log |
| No gen AI for eligibility determinations | Planning answers only; eligibility questions route to staff |
| No translation of vital documents without the language access team | No machine translation; route to that team |
| No impersonation | Drafts in the department's voice; staff add name and approval |

**Pilot ask:** a supervised shadow-mode trial alongside one planning cycle, on authorized real records with an approved model. Compare errors, review time and decisions against the normal process. Owner validation and security review before any operational use.

## 10. Seven lanes

| # | Lane | Owns |
|---|---|---|
| 1 | Data | SQLite access module, profiles, labels, ticket signals, BuildBPS links, budget traps, re-check the four cases |
| 2 | Evidence and agent | `find_conflicts`, overrides, citations, Grok tool loop, family and committee drafts |
| 3 | Optimizer and scenarios | Bottom-up options, MILP, commitments, counterfactual, stress toggle, `scope_changes[]` in every comparison, solver tests |
| 4 | PDF extraction | 30 consultant reports with page citations; extraction scored against the systems table; feeds Lane 2 |
| 5 | Frontend | Three screens, override review, raw-vs-corrected view with the **Scope Changed** callout, sign-off, export |
| 6 | Evaluation and governance | Test fixtures, headline check, red team, audit log, Evaluation tab |
| 7 | Tech lead and integration | `CLAUDE.md`, contracts, hourly merges, MCP and tunnel, demo build, backup recording, submission |

P2 extras (capital history, energy, MSBA) go to whichever lane finishes P0 first. Each lane owns its folders and merges hourly; `main` always runs. Claude agents may work in isolated worktrees; people own verification. One data module and one solver: no duplicates.

## 11. Schedule and cut order

| Time | Milestone |
|---|---|
| 9:30 | `CLAUDE.md` + contracts on `main`, including coverage assumptions; lanes branch |
| 10:30 | Grok Bot reaches the backend and gets a real record back |
| 11:00 | Check-in on the form: real data + one tool or solver run |
| 11:30 | Quincy answer and TechBoston override work end to end |
| 1:30 | Corrected snapshot → plan → counterfactual → sign-off runs end to end |
| 2:15–2:30 | Feature freeze; rehearse; record backup |
| 3:00 | Final update on the form |

If a milestone has passed, compress to the next one rather than restart.

**Cut order:** P2 extras → resilient / minimum-budget variants → stress toggle → PDF extraction breadth (keep the Boston Latin Academy PDF) → Calculation Inspector → brute-force breadth.

**Never cut:** one cited conflict, an accepted override that changes optimizer inputs, the Scope Changed callout, a feasible plan, the counterfactual, the Quincy public answer, real tests, final sign-off and export. If a core piece is missing at 3:00, say so; never fake it.

## 12. Demo

**Three-minute pitch:**

| Time | What happens |
|---|---|
| 0:00–0:20 | "Quincy parents have asked about their heat five times in two years. The district has $900M and far more need." |
| 0:20–0:50 | Quincy: Grok shows it's the controls and steam traps, not the boiler. Staff approve the family answer. |
| 0:50–1:40 | TechBoston: rated Good, 171 failure tickets. Grok proposes an override; staff approve. Raw vs corrected plan: same school funded, and the Scope Changed callout reads "Boiler: Excluded → Included, +$3.90M". "Right school, wrong repairs." |
| 1:40–2:15 | A parent asks "why not Community Academy?" Force it in; show what drops out and the cost. |
| 2:15–2:40 | Final sign-off; memo and CSV export; Evaluation numbers. |
| 2:40–3:00 | Swappable model, staff sign-off, shadow-mode pilot ask. |

**Table judging:** one complete flow first, then by judge: Boston Latin Academy conflict and citations (Liapis), override review design (Torres), Evaluation tab and solver checks (Spielberg), policy fit and public answer (Evans). Stress toggle and Calculation Inspector live here, not in the pitch.

| Rubric | What we show |
|---|---|
| Owner impact (30%) | A cited answer to a question asked five times; a plan that fixes what is actually failing |
| Works on the data (25%) | Real joins on the organizers' files, labels everywhere, PUBLIC data backing each case |
| Creativity and execution (25%) | Corrections change the optimizer's inputs; live counterfactual |
| Adoptable in government (20%) | Separate approvals, audit trail, tests, export, policy fit, pilot path |

**Closing line:** SchoolImpact+ checks the evidence before spending the money, shows the trade-offs behind every school investment, and gives officials a plan they can explain, challenge and approve.

---

**Basis:** consolidates the team's master spec with the review fixes: corrected budget framing, the bottom-up cost link, the system-level pre-check result, Quincy/TechBoston roles separated, P0 reduced, lanes rebalanced, contracts added. Data figures come from queries on `schools.sqlite`; no implementation, benchmark or live Grok run exists yet.
