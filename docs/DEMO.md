# SchoolImpact+ demo script

**Slides:** https://schoolimpact.up.railway.app/deck/ (arrows or click to move, F fullscreen, N speaker notes) · **App:** https://schoolimpact.up.railway.app · **Grok Bot:** Sarvesh's Grok account, connector "SchoolImpact+" → `/api/mcp`
**One line:** Grok investigates, staff approve, Python plans. Check the evidence before spending the money.

---

## Before every run (2 minutes)

1. **Reset the hosted app** (reviews are final by design, so each judge pair needs a fresh queue):
   ```powershell
   $env:DEMO_PASSCODE = "<passcode from the team chat>"
   python tools/reset_demo.py --hosted --url https://schoolimpact.up.railway.app
   ```
   Expect: `escalated BPS-049 Roof` and `proposed BPS-124 Boiler / heating plant`, and "evaluation warmed".
2. **Reload the browser** at https://schoolimpact.up.railway.app (the plan on screen lives in page memory).
3. Browser zoom 100%, window wide (1440+ px). Close other tabs. Type the passcode once if asked.
4. **Warm up the Grok agent team once** (Ask Grok agents → run the TechBoston preset; it should end with "Mode: live Grok API" and a briefing).
5. **Grok Bot tab open** (Sarvesh's phone or laptop), connector pointing at the Railway URL; one warm-up question answered.
6. **Backup recording** ready to play if Wi-Fi, WebGL or Grok fails (see the end).

Fallbacks: no 3D → press **2D**. No Grok → drafts say "Mode: manual" honestly; skip the Grok Bot segment and say the in-app loop is the backup path.

---

## The 3-minute pitch

| Time | Say | Do |
|---|---|---|
| 0:00–0:20 | "Parents at Quincy Elementary asked about their heat **five times in two years**. Boston has $900M for five years and far more need. Every choice must be defended in public, and the records disagree with each other." | Evidence screen is open: the 3D map of 141 buildings. |
| 0:20–0:45 | **The Grok agent team.** "Grok runs the investigation as a team. A lead Grok splits the question; an Evidence Investigator, Community Voice and a Capital Planner work in parallel through our tools; the lead writes the briefing; code checks every number. No agent can approve anything." | Header → **Ask Grok agents** → preset *TechBoston's boiler is rated Good…* → **Ask the Grok team**. Narrate the lead's plan, the three columns filling with tool calls, the map flying to TechBoston, then the briefing with "✓ numbers traced". Takes about 8–10 s live (fast Grok model). If Grok is slow, close the drawer and continue; the run keeps going. (Grok Bot on Sarvesh's phone is the extra moment, see below.) |
| 0:45–1:20 | **The contradiction.** "TechBoston's boiler is rated **Good**. The building says otherwise: **171 failure tickets**, staff minutes calling it the third winter of outages, the 2015 assessment already 'Moderate'. The evidence check proposed a correction; a person decides." | Back in the app: the camera has flown into TechBoston in 3D, its real footprint in red. Point at the 171 panel, the cited evidence, and the ▲ Boiler in the systems schematic. Type a reason → **Accept correction**. |
| 1:20–2:00 | **Right school, wrong repairs.** "Same solver, same budget, with and without the correction. TechBoston was funded both times, but the original plan **left out the one system that keeps failing**. Now the boiler is in: **+$3.90M line item**. To stay inside $900M, five other schools move to a cheaper option. The tool shows every trade-off." | **Plan** → Run plan (98 schools, $899.7M) → **Compare with corrections** → the brick **Scope Changed** callout. |
| 2:00–2:25 | **Defend it in public.** "A family answer, drafted by Grok from a fact sheet Python built. Every number traced to the data, every claim cited. Staff edit and send." | **Decision** → Draft with Grok (Quincy). Point at "Every number and citation traced to the data" and the citations. |
| 2:25–2:45 | **Proof.** "We measure ourselves: **1,523 of 1,527 checks pass**, and we show the failures." | **Evaluation** tab. Then **Approve plan** → audit trail, CSV. |
| 2:45–3:00 | **Adoption.** "Runs on files BPS already has. Staff approve every change. The model is swappable for a City-approved one. Real and simulated data are labeled on every number. Ask: a shadow-mode pilot alongside one BPS planning cycle." | Stop on the approved plan. |

**Numbers to say exactly** (lane 2's convention): "+$3.90M **line item**" and "+$4.39M **at mid**" for TechBoston. The whole plan moves only **+$241K** because five schools switch option; never say "plan spend +$4.39M".

---

## Table judging (Round 1, judges in pairs)

Open with one full flow, then follow the judge:

| Judge | Lead with |
|---|---|
| **Stamati Liapis** (Enlaye, construction risk) | Boston Latin Academy: the roof table says 2016/rated 2, the consultant PDF says 1998/rated 4 with leaks. The tool **escalates** instead of picking one. Click BLA on the map. |
| **Gabriela Torres** (MA AI Hub, human–AI interaction) | The review card: one correction at a time, name and reason required, no bulk approve; separate final plan approval; "Grok declined to draft" for district-wide questions. |
| **Nathan Spielberg** (Tamarin AI, data rigor) | Evaluation tab: solver 100/100 brute-force agreement, PDF extraction 540/540 rows, and the 4 failed checks shown openly (the BLA roof disagreement and the agent-only "condition 4" case). Data errors surfaced, not hidden: BPS-022C has a wrong-sign longitude in the source, and the map says so. |
| **Michael Evans** (City of Boston) | Staff sign-off, audit log, provenance badges, no machine translation, swappable model under the City's Gen AI policy, shadow-mode pilot. |

**Extra moments if there's time:**
- **Grok Bot from the phone**: *"Which schools have a boiler rated Good but many boiler-failure tickets? Cite the evidence."* Same tools, over MCP.
- **Agent team, other presets**: Quincy Elementary heat (Community Voice leads), O'Bryant overcrowding (Capital Planner runs "why not this school?").
- **"Why not our school?"**: Plan → Deferred tab → *Why not this school?* on any deferred school → what gets deferred to make room.
- **Stress check**: high costs + no MSBA → **$175.6M shortfall**, re-plan funds 94 schools.
- **Grok Bot, open question**: *"What have parents raised about Quincy, and what does the evidence say?"* → it answers with citations (boiler fine; controls and steam traps).

---

## Likely questions

| Question | Answer (point at the screen) |
|---|---|
| "Is this really multi-agent?" | Yes: a lead Grok writes a JSON plan, three specialist Groks run at the same time with different tools and roles, each with its own limits; every tool call is on screen. Code (not a model) audits numbers and citations. Endpoint: `POST /api/agent/orchestrate`. |
| "What if Grok is wrong?" | Grok never produces a number and cannot approve. Proposals come from a deterministic evidence check; drafts are rewrites of a Python fact sheet, grounding-checked. Evaluation tab shows measured accuracy. |
| "Is this real data?" | Every value carries Public / Derived / Simulated. Public: BuildBPS 2015, DESE enrollment, building locations. Simulated: current conditions, tickets, minutes, costs, the organizers' stand-ins for internal records. |
| "Why did five other schools change?" | Adding TechBoston's boiler costs money; the solver re-balances within $900M. That is the trade-off staff need to see. |
| "Could BPS use this next month?" | It reads exports they already have (systems, work orders, capital plan, minutes). Shadow-mode pilot: staff work as usual, we compare. |
| "Security?" | Every change needs a person's name and reason and lands in the audit log; the hosted demo also requires a passcode; Grok Bot has its own token and no approval tools. |
| "Why not just a dashboard?" | A dashboard would have funded TechBoston's repairs without the boiler. The tool caught it. |

---

## Grok Bot: role and limits

- **Grok Bot is the investigator; the web app is the approval desk.** Open questions across buildings, meeting prep, live "why not our school?" happen in Grok Bot through our 14 MCP tools. Accepting, re-planning and sign-off happen only in the app.
- **Do not let Grok Bot file a new TechBoston proposal on stage.** The evidence check already filed it (one open proposal per building and system), and it re-seeds on every reset, because `/api/conflicts` re-syncs on each load. An agent-made "condition 4" proposal would also change the plan outcome (eval case 4/6). Use Grok Bot to *find and explain* the TechBoston case, then accept the existing proposal in the app.
- The in-app Investigate path (backend + Grok API) is the fallback when Grok Bot is unavailable.

---

## Backup recording (record by 2:30)

1. Reset (above), reload, close other apps and notifications.
2. Windows: **Win + Alt + R** starts and stops a Game Bar recording of the browser window (or use OBS).
3. Record the 3-minute path once, with narration, at 1440 px wide.
4. Check it plays, then put it on the presenting laptop's desktop as `SchoolImpact-demo.mp4`.
