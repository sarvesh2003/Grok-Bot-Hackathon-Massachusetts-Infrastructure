---
version: 1
slug: "src-app-tsx"
primary_target: "src/App.tsx"
related_targets: ["src/screens/EvidenceScreen.tsx","src/screens/ScenarioLab.tsx","src/screens/DecisionReview.tsx"]
---

# SchoolImpact+ app screens

Scope: the three working screens (Evidence & Questions, Capital Planning & Scenario Lab, Decision Review). Visitor mode: Operate. Audience: BPS capital planning staff at a laptop in a bright room; judges at a table. Task: review evidence, accept corrections one at a time, plan within the envelope, defend decisions. Constraints: provenance label on every value, MOCK badge in mock mode, no bulk approve, no numbers computed outside the backend.

## Direction contract

THESIS: A modern, polished staff tool at Linear / Vercel / Stripe craft: one decision leads each screen, everything else steps back behind tabs. Replaces the Capital Budget Book direction, which the user rejected as plain, dense and awkward to navigate.

OWN-WORLD: Light neutral canvas (#fafafa) and white surfaces, zinc text ramp, one indigo accent (#5b5fc7), amber reserved for corrections and changes, green for accepted, red for critical. Geist for UI, tabular figures, 8px radii, 1px zinc borders, soft offset shadows on raised cards only.

STORY: Staff see what needs attention, open a building, read one review card that states the conflict, its cited evidence and the cost change, decide in place, then step to Plan.

FIRST VIEWPORT: Top bar: logo, three step tabs (Evidence, Plan, Decision), envelope pill and mode badge at right. Body: 288px "Needs attention" list | detail: building header with four quiet stats, the review card leading, the public question card, then tabs for Systems / Tickets / 2015 assessment.

FORM: Category standard (canon), chosen by the user after rejecting the rolled direction; seed:1efe493c59d6bfeb. Craft bar: Linear, Vercel, Stripe.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
