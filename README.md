# SchoolImpact+

**Live app: https://schoolimpact.up.railway.app** · **Slides: https://schoolimpact.up.railway.app/deck/**

Grok Bot Hackathon: Massachusetts Infrastructure · K-12 Schools track · Team ImagineLosing

**Grok investigates. Staff approve. Python plans.** SchoolImpact+ helps Boston Public Schools capital planners spend a $900M five-year envelope on the right repairs. A team of Grok agents investigates conflicting school-building evidence (system ratings, work orders, consultant PDFs, committee minutes). Staff accept or reject each proposed correction, and a deterministic optimizer (MILP) re-plans the $900M on the corrected inputs. Grok never produces a number.

**Try it (3 minutes):**
1. **Evidence:** the 3D map opens on TechBoston Academy. Its boiler is rated Good, but the building has 171 boiler-failure tickets. Click **Ask Grok agents** to watch a lead Grok and three specialist Groks investigate in parallel, with every number checked by code.
2. Enter a name and a reason, then **Accept correction**.
3. **Plan:** Run plan → **Compare with corrections**. Scope Changed: TechBoston's boiler goes from excluded to included (+$3.90M line item); five other schools switch option to stay inside $900M.
4. **Decision:** Grok drafts the answer to Quincy Elementary's parents from a fact sheet Python built; the **Evaluation** tab shows 1,523 of 1,527 checks passing; approve the plan.

Actions that change data need the team's demo passcode; **Reset demo** (top right) restores the starting state.

**Grok Bot:** connects over MCP at `/api/mcp` (bearer token, 14 read tools plus propose-only; no approval tools).

**Docs:** `docs/SPEC.md` (design), `docs/API.md` (endpoints), `docs/DEMO.md` (demo script), `CLAUDE.md` (team rules). Data: organizers' public, derived and simulated records; every value is labeled.
