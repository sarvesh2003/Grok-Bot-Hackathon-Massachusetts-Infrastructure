# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Primary: Boston Public Schools facilities and capital planning staff. They review conflicting evidence about school buildings, approve or reject corrections one at a time, build a budget-constrained capital plan, and prepare answers they must defend in public to the School Committee, City Council and families. (Confirmed.)

Secondary: hackathon judges evaluating the tool at a table on a laptop, in a bright office room (Grok Bot Hackathon, Dec 5, 2026). They see it as the real staff tool, not a pitch surface. (Confirmed.)

## Product Purpose

SchoolImpact+ checks the evidence before spending the money. Grok investigates conflicting building records (consultant ratings, maintenance tickets, historical assessments, meeting minutes) and proposes cited corrections; staff accept or reject each; a deterministic optimizer then plans the capital budget on the corrected inputs and answers "why not our school?" with a recomputed trade-off. Success: a plan staff can explain, challenge and approve, with every number traceable.

## Positioning

Evidence correction changes the plan itself, not just the report: "right school, wrong repairs." Grok investigates; deterministic Python calculates; staff decide.

## Operating Context

- Three screens: Evidence & Questions, Capital Planning & Scenario Lab, Decision Review.
- Workflow: public concern → building evidence → proposed correction → staff review → plan → counterfactual → sign-off → family answer and committee brief → export.
- Used at a desk on a laptop; read closely; demoed live to judges at a table.

## Capabilities and Constraints

- Stack: Vite + React + TypeScript + Tailwind 4 in `frontend/`; types mirror `backend/app/contracts.py`.
- Every value carries a provenance label: PUBLIC (real published), DERIVED (computed), SIMULATED (synthetic stand-in). Simulated findings are not real conditions of real schools.
- Mock mode shows fixtures with a visible MOCK badge; a failed live call shows as an error, never replaced by fixtures.
- Approval is a human action only; the agent proposes, never approves. No bulk approve for corrections.
- Missing data is shown as unavailable, never zero.

## Evidence on Hand

- Organizers' data (Boston Public Schools, 141 buildings): `fixtures/` in the repo root, generated from `schools.sqlite`.
- Demo cases: Quincy Elementary (heat complaint raised 5 times; data points to controls, not the boiler), TechBoston (boiler rated Good, 171 failure tickets; correction adds +$3,904,000 replacement line), Boston Latin Academy (roof sources conflict), O'Bryant vs Community Academy (overcrowded vs under half full).
- No testimonials, customers, savings figures or staff-time baselines exist; none may be invented.

## Product Principles

1. Evidence before money: no plan without checked inputs.
2. Show provenance on every number; never blur real and simulated.
3. People decide; the system proposes and calculates.
4. Explainable in public: every recommendation must survive a family's question at a meeting.

## Accessibility & Inclusion

Readable on a laptop in a bright room; status never conveyed by color alone (labels and text accompany every color state).

## Brand Commitments

Visual bar (confirmed by the user, Dec 5 2026, after rejecting the Capital Budget Book direction as too plain, too dense and awkward to navigate): a modern, polished product at the craft level of Linear, Vercel and Stripe dashboards. Familiar conventions executed impeccably over concept styling.
