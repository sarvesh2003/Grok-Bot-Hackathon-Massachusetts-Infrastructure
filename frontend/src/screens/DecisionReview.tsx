// Step 3: Decision (P4-B). Explain the plan, approve it as a separate staff act, keep the record.
import { useState } from 'react'
import { ApiError, api, useApi } from '../api'
import { Button, Card, ErrorBox, LabelBadge, Loading, Unavailable, usd } from '../components/ui'
import { currentPlan, usePlan } from '../planStore'
import type { AuditEvent, DecisionRecord, EvidenceRecord, Label, PublicConcern } from '../types'

// POST /api/agent/draft: Python builds a cited fact sheet; Grok only rewrites it; every number is grounding-checked.
interface Fact { statement: string; evidence_ids: string[]; label: Label }
interface Draft {
  run_id: string; kind: string; mode: string; status: string; text: string | null
  citations: EvidenceRecord[]; numbers_checked: boolean; abstained: boolean; abstain_reason: string | null
  facts: Fact[]; disclaimer: string; requires_staff_review: boolean; note: string | null
}
// GET /api/eval
interface Suite { name: string; description: string; passed: number; total: number; failures: unknown[]; sample: string | null; measured_at: string; error: string | null; owner: string }
interface EvalReport { suites: Suite[]; measured_at: string; seconds: number; note: string }

const asError = (e: unknown, path: string) => (e instanceof ApiError ? e : new ApiError(path, null, String(e)))
const field = 'mt-1.5 w-full border-2 border-ink bg-surface px-3 text-[15px] placeholder:text-ink-3 focus:outline-none focus:ring-2 focus:ring-accent/30'

export default function DecisionReview() {
  const state = usePlan()
  const plan = currentPlan(state)
  const [tab, setTab] = useState<'answers' | 'audit' | 'eval'>('answers')

  if (!plan) {
    return (
      <div className="px-8 py-8">
        <Card raised>
          <div className="py-10 text-center">
            <h1 className="text-2xl font-black tracking-[-0.02em]">No plan to review yet</h1>
            <p className="mx-auto mt-2 max-w-[48ch] text-[15px] text-ink-2">Run the capital plan on the Plan step first. The plan you see there is the one you approve here.</p>
            <a href="#/plan" className="mt-5 inline-flex h-11 items-center bg-accent px-5 text-sm font-bold text-white hover:bg-accent-hover">Go to Plan</a>
          </div>
        </Card>
      </div>
    )
  }

  return (
    <div className="grid grid-cols-[minmax(0,1fr)_360px] gap-6 px-8 py-6">
      <div className="min-w-0 space-y-5">
        <section className="flex flex-wrap items-end justify-between gap-6 border-2 border-ink bg-surface px-6 py-5">
          <div>
            <h1 className="text-[28px] font-black leading-none tracking-[-0.02em]">Decision review</h1>
            <p className="mt-2 text-sm text-ink-2">
              Plan {plan.id} · {state.corrected ? `with accepted corrections (${state.correctedSnapshotId})` : 'on original records'} · solver {plan.solver_status}
            </p>
          </div>
          <dl className="flex gap-8">
            <div><dt className="text-[13px] text-ink-2">Planned spend <LabelBadge label="DERIVED" /></dt><dd className="mt-0.5 text-[26px] font-extrabold tabular-nums">{usd(plan.spend_usd, 1)}</dd></div>
            <div><dt className="text-[13px] text-ink-2">Schools funded</dt><dd className="mt-0.5 text-[26px] font-extrabold tabular-nums">{plan.selected.length}</dd></div>
            <div><dt className="text-[13px] text-ink-2">Deferred</dt><dd className="mt-0.5 text-[26px] font-extrabold tabular-nums">{plan.deferred_building_ids.length}</dd></div>
          </dl>
        </section>

        <section className="border border-line bg-surface">
          <div role="tablist" className="flex gap-1 border-b-2 border-ink px-3 pt-2">
            {([['answers', 'Public answers'], ['audit', 'Audit history'], ['eval', 'Evaluation']] as const).map(([id, label]) => (
              <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
                className={`px-3.5 py-2.5 text-sm font-bold ${tab === id ? 'bg-ink text-white' : 'text-ink-2 hover:text-ink'}`}>{label}</button>
            ))}
          </div>
          <div className="px-6 py-5">
            {tab === 'answers' && <Answers portfolioId={plan.id} />}
            {tab === 'audit' && <Audit />}
            {tab === 'eval' && <Evaluation />}
          </div>
        </section>
      </div>

      <aside className="sticky top-[80px] space-y-4 self-start">
        <Approval portfolioId={plan.id} snapshotId={plan.request.snapshot_id} />
        <Card title="Export">
          <p className="text-sm text-ink-2">The approved plan as CSV, one row per funded school with its option, cost and source labels.</p>
          <a href={`/api/export/${encodeURIComponent(plan.id)}.csv`} download
            className="mt-3 inline-flex h-11 items-center border-2 border-ink bg-surface px-4 text-sm font-bold hover:bg-canvas">Download CSV</a>
        </Card>
      </aside>
    </div>
  )
}

// --- Final approval: a separate, explicit staff act ---------------------------------------

function Approval({ portfolioId, snapshotId }: { portfolioId: string; snapshotId: string }) {
  const [by, setBy] = useState(() => localStorage.getItem('reviewerName') ?? '')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<ApiError | null>(null)
  const [record, setRecord] = useState<DecisionRecord | null>(null)
  const ready = by.trim().length > 1 && reason.trim().length > 3

  async function approve() {
    setBusy(true); setErr(null)
    try {
      localStorage.setItem('reviewerName', by.trim())
      setRecord(await api.post<DecisionRecord>('/api/decisions', { portfolio_id: portfolioId, snapshot_id: snapshotId, approved_by: by.trim(), reason: reason.trim() }))
    } catch (e) { setErr(asError(e, '/api/decisions')) } finally { setBusy(false) }
  }

  if (record) {
    return (
      <section className="border-2 border-ok bg-ok-bg px-5 py-4">
        <p className="text-[15px] font-black text-ok">Plan approved</p>
        <p className="mt-1 text-sm">By <b className="font-bold">{record.approved_by}</b> · {new Date(record.approved_at).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}</p>
        <p className="mt-1 text-sm text-ink-2">“{record.reason}”</p>
        <p className="mt-2 text-xs text-ink-3">Decision {record.id}. Any later change creates a new version that needs approval again.</p>
      </section>
    )
  }

  return (
    <section className="border-2 border-ink bg-surface px-5 py-5">
      <h2 className="text-[17px] font-black">Approve this plan</h2>
      <p className="mt-1 text-[13px] leading-relaxed text-ink-2">Separate from approving evidence corrections. Your name and reason go in the audit log. Nothing is committed to a budget by this tool.</p>
      <label className="mt-4 block text-[13px] font-bold">Approved by
        <input value={by} onChange={(e) => setBy(e.target.value)} placeholder="Your name" className={`${field} h-11 font-normal`} /></label>
      <label className="mt-3 block text-[13px] font-bold">Reason
        <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} placeholder="Why this plan is ready for the committee" className={`${field} resize-none py-2 font-normal`} /></label>
      <Button variant="primary" className="mt-4 w-full" disabled={!ready || busy} onClick={approve}>{busy ? 'Recording…' : 'Approve plan'}</Button>
      {!ready && <p className="mt-2 text-xs text-ink-3">Add your name and a reason to approve.</p>}
      {err && <div className="mt-3"><ErrorBox error={err} /></div>}
    </section>
  )
}

// --- Public answers drafted by Grok from a Python fact sheet, reviewed by staff ----------------

function Answers({ portfolioId }: { portfolioId: string }) {
  const concerns = useApi<PublicConcern[]>('/api/concerns')
  const [kind, setKind] = useState<'family' | 'committee'>('family')
  const [concernId, setConcernId] = useState<string>('')
  const [draft, setDraft] = useState<Draft | null>(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<ApiError | null>(null)
  const [showFacts, setShowFacts] = useState(false)
  // Default to the most-raised question tied to a building (Quincy's heat complaint); district-wide ones make Grok abstain.
  const mostAsked = concerns.data ? [...concerns.data].sort((a, b) => Number(!!b.building_id) - Number(!!a.building_id) || b.times_raised - a.times_raised)[0] : undefined
  const concern = concerns.data?.find((c) => c.id === (concernId || mostAsked?.id))

  async function make() {
    if (!concern) return
    setBusy(true); setErr(null)
    try {
      const d = await api.post<Draft>('/api/agent/draft', {
        kind, concern_id: concern.id, building_id: concern.building_id ?? undefined,
        portfolio_id: kind === 'committee' ? portfolioId : undefined, mode: 'auto',
      })
      setDraft(d); setText(d.text ?? ''); setShowFacts(false)
    } catch (e) { setErr(asError(e, '/api/agent/draft')) } finally { setBusy(false) }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="grid grid-cols-2 border-2 border-ink">
          {([['family', 'Answer to families'], ['committee', 'Committee brief']] as const).map(([k, label]) => (
            <button key={k} onClick={() => { setKind(k); setDraft(null) }} aria-pressed={kind === k}
              className={`h-10 px-3.5 text-sm font-bold ${kind === k ? 'bg-ink text-white' : 'bg-surface text-ink hover:bg-canvas'}`}>{label}</button>
          ))}
        </div>
        <label className="min-w-[260px] flex-1 text-[13px] font-bold">About
          <select value={concern?.id ?? ''} onChange={(e) => setConcernId(e.target.value)} className={`${field} h-11 font-normal`}>
            {concerns.loading && <option>Loading…</option>}
            {concerns.data?.map((c) => <option key={c.id} value={c.id}>{c.times_raised}× · {c.text.slice(0, 84)}{c.text.length > 84 ? '…' : ''}</option>)}
          </select></label>
        <Button variant="primary" disabled={busy || !concern} onClick={make}>{busy ? 'Drafting…' : draft ? 'Draft again' : 'Draft with Grok'}</Button>
      </div>
      {concerns.error && <ErrorBox error={concerns.error} onRetry={concerns.reload} />}
      {err && <ErrorBox error={err} />}

      {draft && (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
          <div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="border border-accent bg-accent-50 px-2 py-0.5 font-bold uppercase tracking-[0.04em] text-accent">AI-assisted · staff review required</span>
              <span className="border border-line px-2 py-0.5 font-semibold text-ink-2">Mode: {draft.mode} · run {draft.run_id}</span>
              {!draft.abstained && (
                <span className={`border px-2 py-0.5 font-bold ${draft.numbers_checked ? 'border-ok bg-ok-bg text-ok' : 'border-bad bg-bad-bg text-bad'}`}>
                  {draft.numbers_checked ? 'Every number and citation traced to the data' : 'Some numbers not traced: do not send'}
                </span>
              )}
            </div>
            {draft.abstained ? (
              <p className="mt-3 border-2 border-change-line bg-change-bg px-4 py-3 text-[15px]"><b className="font-bold">Grok declined to draft.</b> {draft.abstain_reason}</p>
            ) : (
              <textarea value={text} onChange={(e) => setText(e.target.value)} rows={12} aria-label="Draft text (editable)"
                className={`${field} mt-3 max-w-[75ch] py-3 leading-relaxed`} />
            )}
            <p className="mt-2 max-w-[75ch] text-xs text-ink-3">{draft.disclaimer}{draft.note ? ` ${draft.note}` : ''}</p>
            {draft.facts.length > 0 && (
              <div className="mt-3">
                <button onClick={() => setShowFacts((v) => !v)} className="text-sm font-bold text-accent underline underline-offset-4">
                  {showFacts ? 'Hide' : 'Show'} the fact sheet Grok rewrote ({draft.facts.length} facts, every number from Python)
                </button>
                {showFacts && (
                  <ul className="mt-2 space-y-1.5 text-sm">
                    {draft.facts.map((f, i) => <li key={i} className="border border-line bg-canvas px-3 py-2">{f.statement} <LabelBadge label={f.label} /></li>)}
                  </ul>
                )}
              </div>
            )}
          </div>
          <div>
            <h3 className="text-xs font-bold text-ink-3">Citations · {draft.citations.length}</h3>
            <ol className="mt-2 max-h-[440px] space-y-2 overflow-y-auto">
              {draft.citations.map((c, i) => (
                <li key={c.id} className="border border-line bg-canvas px-3 py-2 text-sm">
                  <span className="mr-1.5 font-bold text-ink-3">{i + 1}</span>{c.excerpt ?? `${c.field}: ${c.value}`}
                  <span className="mt-1 flex items-center gap-2 text-xs text-ink-3"><LabelBadge label={c.label} />{c.source_id}{c.page_or_key && c.source_type.endsWith('pdf') ? ` ${c.page_or_key}` : ''}</span>
                </li>
              ))}
              {draft.citations.length === 0 && <li className="text-sm"><Unavailable>No citations returned</Unavailable></li>}
            </ol>
          </div>
        </div>
      )}
    </div>
  )
}

// --- Audit and evaluation --------------------------------------------------------------------

function Audit() {
  const audit = useApi<AuditEvent[]>('/api/audit')
  if (audit.loading) return <Loading />
  if (audit.error) return <ErrorBox error={audit.error} onRetry={audit.reload} />
  if (!audit.data?.length) return <p className="text-sm text-ink-3">No recorded actions yet.</p>
  return (
    <ol className="divide-y divide-line">
      {[...audit.data].reverse().map((a) => (
        <li key={a.id} className="flex flex-wrap items-baseline gap-x-4 gap-y-1 py-2.5 text-sm">
          <span className="w-36 shrink-0 text-xs tabular-nums text-ink-3">{new Date(a.at).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}</span>
          <span className="font-bold">{a.actor}</span>
          <span className="bg-line-soft px-1.5 py-0.5 text-xs font-semibold text-ink-2">{a.action}</span>
          <span className="text-ink-2">{a.target_id}</span>
          {a.reason && <span className="text-ink-3">“{a.reason}”</span>}
        </li>
      ))}
    </ol>
  )
}

const SUITE_GROUPS: [string, (n: string) => boolean][] = [
  ['Demo cases', (n) => n.startsWith('case.')],
  ['Optimizer', (n) => n.startsWith('solver.')],
  ['PDF extraction', (n) => n.startsWith('pdf_')],
  ['Drafts and grounding', (n) => n.startsWith('draft') || n.startsWith('grounding') || n.startsWith('live_model')],
]

function Evaluation() {
  const ev = useApi<EvalReport>('/api/eval')
  const [open, setOpen] = useState<string | null>(null)
  if (ev.loading) return <Loading what="Measuring on the organizers' data (about 30 seconds the first time)" />
  if (ev.error) return <ErrorBox error={ev.error} onRetry={ev.reload} />
  if (!ev.data) return null
  const suites = ev.data.suites
  const applicable = suites.filter((s) => s.total > 0)
  const clean = applicable.filter((s) => s.passed === s.total && !s.error).length
  const checks = applicable.reduce((n, s) => n + s.total, 0)
  const passed = applicable.reduce((n, s) => n + s.passed, 0)
  const groups: [string, Suite[]][] = SUITE_GROUPS.map(([g, f]) => [g, suites.filter((s) => f(s.name))])
  const rest = suites.filter((s) => !SUITE_GROUPS.some(([, f]) => f(s.name)))
  if (rest.length) groups.push(['Other', rest])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end gap-x-10 gap-y-3 border-b-2 border-ink pb-4">
        <div><div className="text-[38px] font-black leading-none tabular-nums">{passed.toLocaleString()}/{checks.toLocaleString()}</div><p className="mt-1 text-sm text-ink-2">checks passed</p></div>
        <div><div className="text-[38px] font-black leading-none tabular-nums">{clean}/{applicable.length}</div><p className="mt-1 text-sm text-ink-2">suites fully passing</p></div>
        <p className="max-w-[56ch] text-xs leading-relaxed text-ink-3">{ev.data.note} Measured {new Date(ev.data.measured_at).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit' })} in {ev.data.seconds.toFixed(0)} s. Failures are listed, not hidden.</p>
      </div>
      {groups.filter(([, xs]) => xs.length).map(([g, xs]) => (
        <section key={g}>
          <h3 className="text-[15px] font-black">{g}</h3>
          <ul className="mt-1 divide-y divide-line">
            {xs.map((s) => {
              const na = s.total === 0
              const ok = !na && s.passed === s.total && !s.error
              return (
                <li key={s.name} className="py-2.5">
                  <div className="grid grid-cols-[minmax(0,1fr)_100px_96px] items-baseline gap-3 text-sm">
                    <span><span className="font-semibold">{s.description}</span><span className="block text-xs text-ink-3">{s.sample}{s.error ? ` · error: ${s.error}` : ''}</span></span>
                    <span className={`text-right font-extrabold tabular-nums ${na ? 'text-ink-3' : ok ? 'text-ok' : 'text-accent'}`}>{na ? 'n/a' : `${s.passed}/${s.total}`}</span>
                    <span className="text-right">
                      {s.failures.length > 0 ? (
                        <button onClick={() => setOpen(open === s.name ? null : s.name)} className="text-xs font-bold text-accent underline underline-offset-4">
                          {s.failures.length} failure{s.failures.length > 1 ? 's' : ''}
                        </button>
                      ) : <span className="text-xs text-ink-3">{na ? '' : 'none'}</span>}
                    </span>
                  </div>
                  {open === s.name && <pre className="mt-2 max-h-48 overflow-auto bg-canvas p-3 text-xs leading-relaxed text-ink-2">{JSON.stringify(s.failures, null, 2)}</pre>}
                </li>
              )
            })}
          </ul>
        </section>
      ))}
    </div>
  )
}
