// Step 2: Plan (P4-B). Run the plan, see what corrections changed, challenge it, stress it.
// Every number here comes from the backend; the UI only formats.
import { useMemo, useState } from 'react'
import { ApiError, IS_MOCK, api, useApi } from '../api'
import { Button, Card, ErrorBox, LabelBadge, Unavailable, usd } from '../components/ui'
import { setPlan, usePlan } from '../planStore'
import type { BuildingProfile, CostScenario, OptionKind, PlanningSnapshot, PortfolioRequest, PortfolioResult, ScenarioComparison, ScopeChange, Selection } from '../types'

const OPTION_TEXT: Record<OptionKind, string> = { repair: 'Repair', renovate: 'Renovate', add_renovate: 'Add + renovate', replace: 'Replace' }
const RAW_SNAPSHOT = 'snap-raw'

interface CounterfactualResponse { result: PortfolioResult; comparison: ScenarioComparison | null; note: string | null }
interface StressResponse {
  result: PortfolioResult; comparison: ScenarioComparison | null; shortfall_usd: number; original_spend_usd: number
  original_spend_at_stress_usd: number; budget_usd: number; cost_scenario: CostScenario; msba_rate: number; calculation_id: string; note: string | null
}

/** The backend reports an option switch as a removed + added pair for the same school. Separate them. */
function split(c: ScenarioComparison) {
  const addedIds = new Set(c.added.map((x) => x.building_id))
  const removedIds = new Set(c.removed.map((x) => x.building_id))
  return {
    added: c.added.filter((x) => !removedIds.has(x.building_id)),
    dropped: c.removed.filter((x) => !addedIds.has(x.building_id)),
    switched: c.added.filter((x) => removedIds.has(x.building_id)).map((to) => ({ to, from: c.removed.find((r) => r.building_id === to.building_id)! })),
  }
}

const asError = (e: unknown, path: string) => (e instanceof ApiError ? e : new ApiError(path, null, String(e)))

export default function ScenarioLab() {
  const plan = usePlan()
  const buildings = useApi<BuildingProfile[]>('/api/buildings')
  const names = useMemo(() => new Map(buildings.data?.map((b) => [b.building_id, b.name]) ?? []), [buildings.data])
  const name = (id: string) => names.get(id) ?? id

  const [budgetM, setBudgetM] = useState(900)
  const [scenario, setScenario] = useState<CostScenario>('mid')
  const [weights, setWeights] = useState({ severity: 1, life_safety: 2, hvac: 1.5 })
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState<ApiError | null>(null)
  const [stress, setStress] = useState<StressResponse | null>(null)
  const [cf, setCf] = useState<{ building: string; option: OptionKind; res: CounterfactualResponse } | null>(null)

  const request = (snapshot_id: string): PortfolioRequest => ({
    snapshot_id, budget_usd: budgetM * 1e6, weights, cost_scenario: scenario, msba_rate: 0, forced: [], excluded: [],
  })

  async function run(label: string, fn: () => Promise<void>) {
    setBusy(label); setErr(null)
    try { await fn() } catch (e) { setErr(asError(e, label)) } finally { setBusy(null) }
  }

  const runPlan = () => run('/api/portfolio', async () => {
    const raw = await api.post<PortfolioResult>('/api/portfolio', request(RAW_SNAPSHOT))
    setPlan({ raw, corrected: null, comparison: null, correctedSnapshotId: null })
    setStress(null); setCf(null)
  })

  const runCompare = () => run('/api/snapshots', async () => {
    if (!plan.raw) return
    // A new snapshot takes every correction staff have accepted so far.
    const snap = await api.post<PlanningSnapshot>('/api/snapshots', { parent_id: RAW_SNAPSHOT })
    if (!snap.accepted_override_ids.length) throw new ApiError('/api/snapshots', null, 'No accepted corrections yet. Accept one on the Evidence step, then compare.')
    const corrected = await api.post<PortfolioResult>('/api/portfolio', request(snap.id))
    const comparison = await withLivePlan(plan.raw, (id) => api.post<ScenarioComparison>('/api/compare', { base_id: id, alt_id: corrected.id }))
    setPlan({ corrected, comparison, correctedSnapshotId: snap.id })
  })

  const current = plan.corrected ?? plan.raw

  /** Plans live in the backend's memory, so after a backend restart the id on screen is unknown (404).
   *  Re-run the same request once and retry, but only if it reproduces the identical plan; otherwise say so. */
  async function withLivePlan<T>(p: PortfolioResult, call: (id: string) => Promise<T>): Promise<T> {
    try { return await call(p.id) } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 404 || !/unknown portfolio/.test(e.message)) throw e
    }
    const stale = new ApiError('/api/portfolio', 404, 'The server no longer has this plan (the backend restarted or the demo was reset). Click Run plan to start again.')
    let fresh: PortfolioResult
    try { fresh = await api.post<PortfolioResult>('/api/portfolio', p.request) } catch { throw stale }
    const key = (r: PortfolioResult) => JSON.stringify([r.spend_usd, r.selected.map((s) => [s.building_id, s.option, s.cost_usd])])
    if (key(fresh) !== key(p)) throw stale
    setPlan(plan.corrected?.id === p.id ? { corrected: fresh } : { raw: fresh })
    return call(fresh.id)
  }

  const runStress = () => run('/api/stress', async () => {
    if (!current) return
    setStress(await withLivePlan(current, (id) => api.post<StressResponse>('/api/stress', { portfolio_id: id, cost_scenario: 'high', msba_rate: 0 })))
  })

  const whyNot = (building: string, option: OptionKind) => run('/api/counterfactual', async () => {
    if (!current) return
    const res = await withLivePlan(current, (id) => api.post<CounterfactualResponse>('/api/counterfactual', { portfolio_id: id, forced: [[building, option]] }))
    setCf({ building, option, res })
    window.scrollTo({ top: 0, behavior: 'smooth' })
  })

  return (
    <div className="grid grid-cols-[300px_minmax(0,1fr)] gap-6 px-6 py-6">
      <aside className="sticky top-[80px] space-y-4 self-start">
        <Card title="Plan settings">
          <label className="block">
            <span className="text-xs font-medium text-ink-2">Five-year budget</span>
            <div className="mt-1 flex h-9 items-center rounded-lg border border-line bg-surface px-3 shadow-card focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/20">
              <span className="text-sm text-ink-3">$</span>
              <input type="number" min={50} max={5000} step={10} value={budgetM} onChange={(e) => setBudgetM(Number(e.target.value) || 0)}
                className="w-full bg-transparent px-1 text-sm tabular-nums focus:outline-none" aria-label="Budget in millions of dollars" />
              <span className="text-sm text-ink-3">M</span>
            </div>
          </label>

          <fieldset className="mt-4">
            <legend className="text-xs font-medium text-ink-2">Cost estimate</legend>
            <div className="mt-1 grid grid-cols-3 rounded-lg bg-line-soft p-0.5">
              {(['low', 'mid', 'high'] as CostScenario[]).map((c) => (
                <button key={c} onClick={() => setScenario(c)} aria-pressed={scenario === c}
                  className={`h-8 rounded-md text-sm font-medium capitalize ${scenario === c ? 'bg-surface text-ink shadow-card' : 'text-ink-2 hover:text-ink'}`}>{c}</button>
              ))}
            </div>
          </fieldset>

          <fieldset className="mt-4 space-y-3">
            <legend className="text-xs font-medium text-ink-2">Priority weights (policy choices)</legend>
            {([['severity', 'Condition severity'], ['life_safety', 'Life safety'], ['hvac', 'Heating & air']] as const).map(([k, label]) => (
              <label key={k} className="block">
                <span className="flex justify-between text-sm"><span>{label}</span><span className="tabular-nums text-ink-2">{weights[k].toFixed(1)}×</span></span>
                <input type="range" min={0} max={3} step={0.5} value={weights[k]} onChange={(e) => setWeights((w) => ({ ...w, [k]: Number(e.target.value) }))}
                  className="mt-1 w-full accent-[var(--color-accent)]" />
              </label>
            ))}
          </fieldset>

          <Button variant="primary" className="mt-5 w-full" disabled={!!busy || budgetM <= 0} onClick={runPlan}>
            {busy === '/api/portfolio' ? 'Planning…' : plan.raw ? 'Re-run plan' : 'Run plan'}
          </Button>
        </Card>

        <div className="rounded-xl border border-line bg-surface px-4 py-3.5 text-xs leading-relaxed text-ink-2">
          <p className="font-medium text-ink">Assumptions <LabelBadge label="DERIVED" /></p>
          <ul className="mt-1.5 list-disc space-y-0.5 pl-4">
            <li>A need is any system rated 3 (Fair) or worse.</li>
            <li>Life safety rated 5 must be funded.</li>
            <li>No MSBA money unless a scenario adds it.</li>
            <li>The budget is a five-year envelope, not a cash-flow schedule.</li>
          </ul>
        </div>
      </aside>

      <div className="min-w-0 space-y-5">
        {err && <ErrorBox error={err} />}
        {!plan.raw ? (
          <Card>
            <div className="py-10 text-center">
              <h1 className="text-xl font-semibold tracking-[-0.01em]">Build the capital plan</h1>
              <p className="mx-auto mt-2 max-w-[52ch] text-sm text-ink-2">
                The optimizer picks at most one option per occupied school within the budget, funds required safety work, and reports what it could not fit.
              </p>
              <Button variant="primary" className="mt-5" disabled={!!busy} onClick={runPlan}>{busy ? 'Planning…' : 'Run plan'}</Button>
            </div>
          </Card>
        ) : (
          <>
            {cf && <CounterfactualCard cf={cf} name={name} onClose={() => setCf(null)} />}
            <Summary plan={current!} corrected={!!plan.corrected} snapshotId={plan.correctedSnapshotId} />
            <Corrections plan={plan} name={name} busy={busy} onCompare={runCompare} />
            <StressCard stress={stress} busy={busy === '/api/stress'} onRun={runStress} name={name} />
            <Selections plan={current!} name={name} onWhyNot={whyNot} busy={!!busy} />
          </>
        )}
      </div>
    </div>
  )
}

// -----------------------------------------------------------------------------------

function Summary({ plan, corrected, snapshotId }: { plan: PortfolioResult; corrected: boolean; snapshotId: string | null }) {
  const ok = plan.solver_status === 'optimal' || plan.solver_status === 'feasible'
  return (
    <section className="rounded-xl border border-line bg-surface px-6 py-5 shadow-card">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold tracking-[-0.01em]">Capital plan</h1>
        <span className={`rounded-full border px-2 py-0.5 text-xs font-medium ${ok ? 'border-ok/25 bg-ok-bg text-ok' : 'border-bad/25 bg-bad-bg text-bad'}`}>
          Solver: {plan.solver_status}
        </span>
        <LabelBadge label="DERIVED" />
        <span className="ml-auto text-xs text-ink-3">{corrected ? `With accepted corrections · ${snapshotId}` : 'Original records'} · {plan.id}</span>
      </div>
      {plan.infeasible_reason && <p className="mt-3 text-sm text-bad">{plan.infeasible_reason}</p>}
      <dl className="mt-4 grid grid-cols-4 gap-6">
        <Fig label="Planned spend" value={usd(plan.spend_usd, 1)} sub={`of ${usd(plan.request.budget_usd, 0)} budget`} />
        <Fig label="Schools funded" value={String(plan.selected.length)} sub={`${plan.deferred_building_ids.length} deferred`} />
        <Fig label="Needs covered" value={plan.needs_covered.toLocaleString()} sub={`${plan.needs_deferred.toLocaleString()} still open`} />
        <Fig label="Cost estimate" value={plan.request.cost_scenario[0].toUpperCase() + plan.request.cost_scenario.slice(1)} sub={`MSBA ${plan.request.msba_rate ? `${Math.round(plan.request.msba_rate * 100)}%` : 'not assumed'}`} />
      </dl>
    </section>
  )
}

function Fig({ label, value, sub }: { label: string; value: string | null; sub?: string }) {
  return (
    <div>
      <dt className="text-xs text-ink-3">{label}</dt>
      <dd className="mt-1 text-2xl font-semibold tabular-nums tracking-[-0.01em]">{value ?? <Unavailable>—</Unavailable>}</dd>
      {sub && <p className="mt-0.5 text-xs text-ink-3">{sub}</p>}
    </div>
  )
}

// --- What the corrections changed: the "right school, wrong repairs" moment ------------

function Corrections({ plan, name, busy, onCompare }: { plan: ReturnType<typeof usePlan>; name: (id: string) => string; busy: string | null; onCompare: () => void }) {
  const c = plan.comparison
  return (
    <Card title="What staff corrections changed" right={c ? `${plan.raw?.id} → ${plan.corrected?.id}` : undefined} raised={!!c?.scope_changes.length}>
      {!c && (
        <div className="flex flex-wrap items-center justify-between gap-4">
          <p className="max-w-[60ch] text-sm text-ink-2">Re-run the same plan with every correction staff have accepted, and compare it with the plan on original records.</p>
          <Button variant="primary" disabled={!!busy} onClick={onCompare}>{busy === '/api/snapshots' ? 'Comparing…' : 'Compare with corrections'}</Button>
        </div>
      )}
      {c && (
        <div className="space-y-4">
          {c.scope_changes.filter((s) => s.override_id).map((s) => <ScopeChanged key={`${s.building_id}-${s.system}`} s={s} name={name} />)}
          {!c.scope_changes.some((s) => s.override_id) && <p className="text-sm text-ink-2">No repair scope changed inside schools funded in both plans.</p>}
          {plan.raw && plan.corrected && <PlanDiff raw={plan.raw} corrected={plan.corrected} c={c} name={name} />}
          {(c.added.length > 0 || c.removed.length > 0) && (() => { const d = split(c); return (
            <>
              {(d.added.length > 0 || d.dropped.length > 0) && (
                <div className="grid gap-4 md:grid-cols-2">
                  <ChangeList title="Newly funded" items={d.added} name={name} tone="ok" />
                  <ChangeList title="No longer funded" items={d.dropped} name={name} tone="bad" />
                </div>
              )}
              {d.added.length === 0 && d.dropped.length === 0 && <p className="text-sm text-ink-2">Every school funded before is still funded.</p>}
              {d.switched.length > 0 && (
                <>
                  <p className="text-sm text-ink-2">To keep the plan within budget, the optimizer moved <b className="font-bold text-ink">{d.switched.length} {d.switched.length === 1 ? 'school' : 'schools'}</b> to a different option:</p>
                  <SwitchList items={d.switched} name={name} />
                </>
              )}
            </>
          ) })()}
          <p className="text-sm text-ink-2">Whole-plan cost change at {plan.corrected?.request.cost_scenario ?? 'mid'}: <b className="font-bold text-ink">{sign(c.cost_delta_usd)}</b>, after the scope change and any option changes above. <LabelBadge label="DERIVED" /></p>
        </div>
      )}
    </Card>
  )
}

/** The bold callout. Wording follows lane 2's convention: line item vs plan cost at mid. */
function ScopeChanged({ s, name }: { s: ScopeChange; name: (id: string) => string }) {
  const verb = s.included_before === s.included_after ? (s.cost_line_after === 'replacement' ? 'Repair → Replace' : 'Cost changed') : s.included_after ? 'Excluded → Included' : 'Included → Excluded'
  return (
    <div className="border-2 border-accent bg-change-bg px-5 py-4">
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-lg font-semibold tracking-[-0.01em]">
        <span>{name(s.building_id)}: {s.system} <span className="text-change">{verb}</span></span>
        <span className="border border-change-line bg-surface px-2 py-0.5 text-xs font-medium text-change">Scope changed · same school, different repairs</span>
      </p>
      <p className="mt-1 text-sm text-ink">
        <b className="font-semibold">{sign(s.delta_line_usd)} line item</b>{s.cost_line_after === 'replacement' ? ' (replacement)' : ''}
        <span className="text-ink-2"> · plan cost {sign(s.delta_mid_usd)} at mid (range {usd(s.delta_low_usd)}–{usd(s.delta_high_usd)})</span>
      </p>
      <p className="mt-1.5 text-xs text-ink-3">From accepted correction {s.override_id} · <a className="underline underline-offset-2 hover:text-ink" href="#/evidence">see the evidence</a></p>
    </div>
  )
}

const sign = (n: number) => `${n >= 0 ? '+' : '−'}${usd(Math.abs(n))}`
const signN = (n: number) => (n === 0 ? '—' : `${n > 0 ? '+' : '−'}${Math.abs(n).toLocaleString()}`)

/** Side by side: the plan on original records vs the plan with accepted corrections. Every figure is solver output; the UI only lines them up. */
function PlanDiff({ raw, corrected, c, name }: { raw: PortfolioResult; corrected: PortfolioResult; c: ScenarioComparison; name: (id: string) => string }) {
  const rows: [string, string | null, string | null, string][] = [
    ['Planned spend', usd(raw.spend_usd, 1), usd(corrected.spend_usd, 1), c.cost_delta_usd === 0 ? '—' : sign(c.cost_delta_usd)],
    ['Schools funded', String(raw.selected.length), String(corrected.selected.length), signN(corrected.selected.length - raw.selected.length)],
    ['Schools deferred', String(raw.deferred_building_ids.length), String(corrected.deferred_building_ids.length), signN(corrected.deferred_building_ids.length - raw.deferred_building_ids.length)],
    ['Needs covered', raw.needs_covered.toLocaleString(), corrected.needs_covered.toLocaleString(), signN(corrected.needs_covered - raw.needs_covered)],
    ['Needs still open', raw.needs_deferred.toLocaleString(), corrected.needs_deferred.toLocaleString(), signN(corrected.needs_deferred - raw.needs_deferred)],
  ]
  const changedIds = [...new Set(c.scope_changes.filter((s) => s.override_id).map((s) => s.building_id))]
  const th = 'px-4 py-2 text-left text-xs font-bold text-ink-2'
  return (
    <div className="space-y-4">
      <div className="border-2 border-ink">
        <p className="flex items-center gap-2 border-b-2 border-ink px-4 py-2.5 text-sm font-black">Original vs corrected plan <LabelBadge label="DERIVED" /></p>
        <table className="w-full text-sm">
          <thead className="bg-canvas"><tr><th className={th}>Same budget, same weights</th><th className={`${th} text-right`}>Original records</th><th className={`${th} text-right`}>With corrections</th><th className={`${th} text-right`}>Change</th></tr></thead>
          <tbody className="divide-y divide-line">
            {rows.map(([label, a, b, d]) => (
              <tr key={label}>
                <td className="px-4 py-2.5">{label}</td>
                <td className="px-4 py-2.5 text-right tabular-nums text-ink-2">{a ?? <Unavailable>—</Unavailable>}</td>
                <td className="px-4 py-2.5 text-right font-bold tabular-nums">{b ?? <Unavailable>—</Unavailable>}</td>
                <td className={`px-4 py-2.5 text-right font-bold tabular-nums ${d === '—' ? 'text-ink-3' : 'text-change'}`}>{d}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {changedIds.map((id) => {
        const before = raw.selected.find((s) => s.building_id === id)
        const after = corrected.selected.find((s) => s.building_id === id)
        const added = new Set(after?.scope_systems.filter((x) => !before?.scope_systems.includes(x)) ?? [])
        const dropped = new Set(before?.scope_systems.filter((x) => !after?.scope_systems.includes(x)) ?? [])
        const side = (title: string, s: Selection | undefined, mark: Set<string>, tone: 'add' | 'drop') => (
          <div className="min-w-0 px-4 py-3">
            <p className="text-xs font-bold text-ink-2">{title}</p>
            {!s ? <p className="mt-1 text-sm"><Unavailable>Not funded</Unavailable></p> : (
              <>
                <p className="mt-1 text-[15px] font-bold">{OPTION_TEXT[s.option]} · <span className="tabular-nums">{usd(s.cost_usd)}</span></p>
                <p className="text-xs text-ink-3">{s.scope_systems.length} systems in scope</p>
                <ul className="mt-2 flex flex-wrap gap-1">
                  {s.scope_systems.map((x) => (
                    <li key={x} className={`px-1.5 py-0.5 text-xs ${mark.has(x) ? (tone === 'add' ? 'bg-accent font-bold text-white' : 'font-bold text-accent line-through') : 'border border-line text-ink-2'}`}>
                      {mark.has(x) && tone === 'add' ? '+ ' : ''}{x.split(' /')[0]}
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )
        return (
          <div key={id} className="border-2 border-ink">
            <p className="border-b-2 border-ink px-4 py-2.5 text-sm font-black">{name(id)}: what the correction changed inside the building</p>
            <div className="grid grid-cols-2 divide-x-2 divide-ink">
              {side('Original records', before, dropped, 'drop')}
              {side('With corrections', after, added, 'add')}
            </div>
          </div>
        )
      })}
    </div>
  )
}

function ChangeList({ title, items, name, tone }: { title: string; items: Selection[]; name: (id: string) => string; tone: 'ok' | 'bad' }) {
  return (
    <div className="rounded-lg border border-line">
      <p className={`border-b border-line px-4 py-2 text-xs font-medium ${tone === 'ok' ? 'text-ok' : 'text-bad'}`}>{title} · {items.length}</p>
      <ul className="divide-y divide-line-soft text-sm">
        {items.length === 0 && <li className="px-4 py-2.5 text-ink-3">None</li>}
        {items.map((i) => (
          <li key={`${i.building_id}-${i.option}`} className="flex justify-between gap-3 px-4 py-2">
            <span className="truncate">{name(i.building_id)} <span className="text-ink-3">· {OPTION_TEXT[i.option]}</span></span>
            <span className="tabular-nums text-ink-2">{usd(i.cost_usd)}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function SwitchList({ items, name }: { items: { from: Selection; to: Selection }[]; name: (id: string) => string }) {
  return (
    <div className="rounded-lg border border-line">
      <p className="border-b border-line px-4 py-2 text-xs font-medium text-change">Same school, different option · {items.length}</p>
      <ul className="divide-y divide-line-soft text-sm">
        {items.map(({ from, to }) => (
          <li key={to.building_id} className="flex justify-between gap-3 px-4 py-2">
            <span className="truncate">{name(to.building_id)} <span className="text-ink-3">· {OPTION_TEXT[from.option]} → {OPTION_TEXT[to.option]}</span></span>
            <span className="tabular-nums text-ink-2">{usd(from.cost_usd)} → {usd(to.cost_usd)}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

// --- Why not our school? ---------------------------------------------------------------

function CounterfactualCard({ cf, name, onClose }: { cf: { building: string; option: OptionKind; res: CounterfactualResponse }; name: (id: string) => string; onClose: () => void }) {
  const c = cf.res.comparison
  const d = c ? split(c) : null
  return (
    <Card raised title={`Why not ${name(cf.building)}?`} right={<Button variant="ghost" onClick={onClose}>Close</Button>}>
      {!c || !d ? (
        <p className="text-sm text-bad">{cf.res.note ?? 'Funding this school is not possible under the current constraints.'}</p>
      ) : (
        <div className="space-y-4">
          <p className="text-[15px] leading-relaxed">
            Funding <b className="font-semibold">{name(cf.building)}</b> ({OPTION_TEXT[cf.option].toLowerCase()}) within the same budget means
            {d.dropped.length ? <> deferring <b className="font-semibold">{d.dropped.length} other {d.dropped.length === 1 ? 'school' : 'schools'}</b></> : ' no other school is deferred'}
            {d.switched.length > 0 && <> and changing the option at <b className="font-semibold">{d.switched.length}</b></>}.
            Plan cost changes by <b className="font-semibold">{usd(c.cost_delta_usd)}</b>; modeled benefit by <b className="font-semibold">{c.benefit_delta.toFixed(0)}</b>.
            <span className="ml-1.5 align-middle"><LabelBadge label="DERIVED" /></span>
          </p>
          <div className="grid gap-4 md:grid-cols-2">
            <ChangeList title="Newly funded" items={d.added} name={name} tone="ok" />
            <ChangeList title="Deferred to make room" items={d.dropped} name={name} tone="bad" />
          </div>
          {d.switched.length > 0 && <SwitchList items={d.switched} name={name} />}
          {cf.res.note && <p className="text-xs text-ink-3">{cf.res.note}</p>}
        </div>
      )}
    </Card>
  )
}

// --- Stress check --------------------------------------------------------------------------

function StressCard({ stress, busy, onRun, name }: { stress: StressResponse | null; busy: boolean; onRun: () => void; name: (id: string) => string }) {
  const d = stress?.comparison ? split(stress.comparison) : null
  const dropped = d?.dropped ?? null
  const switched = d?.switched.length ?? 0
  return (
    <Card title="Stress check: high costs, no MSBA" right={stress ? <LabelBadge label="DERIVED" /> : undefined}>
      {!stress ? (
        <div className="flex items-center justify-between gap-4">
          <p className="text-sm text-ink-2">Re-price this plan at the high cost estimate with no state reimbursement, and see whether it still fits.</p>
          <Button disabled={busy} onClick={onRun}>{busy ? 'Checking…' : 'Run stress check'}</Button>
        </div>
      ) : (
        <div className="space-y-3">
          <dl className="grid grid-cols-3 gap-6">
            <Fig label="This plan at high costs" value={usd(stress.original_spend_at_stress_usd, 1)} sub={`was ${usd(stress.original_spend_usd, 1)}`} />
            <Fig label="Shortfall" value={stress.shortfall_usd > 0 ? usd(stress.shortfall_usd, 1) : 'None'} sub={`against ${usd(stress.budget_usd, 0)}`} />
            <Fig label="Re-plan funds" value={`${stress.result.selected.length} schools`} sub={dropped ? `${dropped.length} drop out${switched ? `, ${switched} change option` : ''}` : 'no feasible re-plan'} />
          </dl>
          {dropped && dropped.length > 0 && (
            <p className="text-sm text-ink-2">Dropped in the re-plan: {dropped.slice(0, 6).map((r) => name(r.building_id)).join(', ')}{dropped.length > 6 ? `, and ${dropped.length - 6} more` : ''}.</p>
          )}
          {stress.note && <p className="text-xs text-ink-3">{stress.note}</p>}
        </div>
      )}
    </Card>
  )
}

// --- Funded / deferred -----------------------------------------------------------------------

function Selections({ plan, name, onWhyNot, busy }: { plan: PortfolioResult; name: (id: string) => string; onWhyNot: (b: string, o: OptionKind) => void; busy: boolean }) {
  const [tab, setTab] = useState<'funded' | 'deferred'>('funded')
  const [pick, setPick] = useState<Record<string, OptionKind>>({})
  const funded = [...plan.selected].sort((a, b) => b.cost_usd - a.cost_usd)
  return (
    <section className="rounded-xl border border-line bg-surface shadow-card">
      <div role="tablist" className="flex gap-1 border-b border-line px-3">
        {([['funded', `Funded`, funded.length], ['deferred', 'Deferred', plan.deferred_building_ids.length]] as const).map(([id, label, n]) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
            className={`-mb-px flex items-center gap-2 border-b-2 px-3 py-3 text-sm font-medium ${tab === id ? 'border-ink text-ink' : 'border-transparent text-ink-3 hover:text-ink'}`}>
            {label}<span className="bg-line-soft px-1.5 text-xs tabular-nums text-ink-2">{n}</span>
          </button>
        ))}
        {IS_MOCK && <span className="ml-auto self-center text-xs text-change">Illustrative fixture, not solver output</span>}
      </div>
      {tab === 'funded' ? (
        <table className="w-full text-sm">
          <thead><tr className="text-left text-xs text-ink-3">
            <th className="px-5 py-3 font-medium">School</th><th className="py-3 pr-4 font-medium">Option</th>
            <th className="py-3 pr-4 font-medium">Needs covered</th><th className="px-5 py-3 text-right font-medium">Cost</th>
          </tr></thead>
          <tbody className="divide-y divide-line-soft">
            {funded.map((s) => (
              <tr key={s.building_id}>
                <td className="px-5 py-2.5"><span className="font-medium">{name(s.building_id)}</span> <span className="text-xs text-ink-3">{s.building_id}</span></td>
                <td className="py-2.5 pr-4">{OPTION_TEXT[s.option]}</td>
                <td className="py-2.5 pr-4 tabular-nums text-ink-2">{s.scope_systems.length} systems</td>
                <td className="px-5 py-2.5 text-right tabular-nums">{usd(s.cost_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <ul className="divide-y divide-line-soft">
          {plan.deferred_building_ids.length === 0 && <li className="px-5 py-4 text-sm text-ink-3">Every planning school is funded.</li>}
          {plan.deferred_building_ids.map((id) => (
            <li key={id} className="flex items-center gap-3 px-5 py-2.5 text-sm">
              <span className="flex-1"><span className="font-medium">{name(id)}</span> <span className="text-xs text-ink-3">{id}</span></span>
              <select value={pick[id] ?? 'repair'} onChange={(e) => setPick((p) => ({ ...p, [id]: e.target.value as OptionKind }))}
                className="h-8 rounded-md border border-line bg-surface px-2 text-sm" aria-label={`Option to fund for ${name(id)}`}>
                {(Object.keys(OPTION_TEXT) as OptionKind[]).map((o) => <option key={o} value={o}>{OPTION_TEXT[o]}</option>)}
              </select>
              <Button disabled={busy} onClick={() => onWhyNot(id, pick[id] ?? 'repair')}>Why not this school?</Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

