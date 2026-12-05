// Step 3: Decision (P4-B). Explain the plan, approve it as a separate staff act, keep the record.
import { useState } from 'react'
import { ApiError, api, useApi } from '../api'
import { Button, Card, ErrorBox, LabelBadge, Loading, Unavailable, usd } from '../components/ui'
import { currentPlan, usePlan } from '../planStore'
import type { AuditEvent, DecisionRecord, EvidenceRecord, PublicConcern } from '../types'

// Drafts come from the agent's investigate endpoint (the dedicated draft endpoint is not built).
interface Grounding { numbers_checked: number; ungrounded_numbers: string[]; unknown_citations: string[]; grounded: boolean }
interface Investigation {
  run_id: string; mode: 'grok_bot' | 'grok_api' | 'manual' | string; status: string; answer: string | null
  findings: EvidenceRecord[]; data_modes: string[]; grounding: Grounding | null; error?: string | null; note?: string | null
}
const MODE_TEXT: Record<string, string> = { grok_bot: 'Grok Bot', grok_api: 'Grok API', manual: 'Manual path (no model call)' }
interface EvalSuite { name: string; passed: number; total: number; failures: unknown[] }
interface EvalResult { suites: EvalSuite[]; measured_at: string }

const asError = (e: unknown, path: string) => (e instanceof ApiError ? e : new ApiError(path, null, String(e)))
const field = 'mt-1 w-full rounded-lg border border-line bg-surface px-3 text-sm shadow-card placeholder:text-ink-3 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20'

export default function DecisionReview() {
  const state = usePlan()
  const plan = currentPlan(state)
  const [tab, setTab] = useState<'answers' | 'audit' | 'eval'>('answers')

  if (!plan) {
    return (
      <div className="px-6 py-6">
        <Card>
          <div className="py-10 text-center">
            <h1 className="text-xl font-semibold tracking-[-0.01em]">No plan to review yet</h1>
            <p className="mx-auto mt-2 max-w-[48ch] text-sm text-ink-2">Run the capital plan on the Plan step first. The plan you see there is the one you approve here.</p>
            <a href="#/plan" className="mt-5 inline-flex h-9 items-center rounded-lg bg-accent px-3.5 text-sm font-medium text-white shadow-card hover:bg-accent-hover">Go to Plan</a>
          </div>
        </Card>
      </div>
    )
  }

  return (
    <div className="grid grid-cols-[minmax(0,1fr)_360px] gap-6 px-6 py-6">
      <div className="min-w-0 space-y-5">
        <section className="flex flex-wrap items-end justify-between gap-6 rounded-xl border border-line bg-surface px-6 py-5 shadow-card">
          <div>
            <h1 className="text-xl font-semibold tracking-[-0.01em]">Decision review</h1>
            <p className="mt-1 text-sm text-ink-2">
              Plan {plan.id} · {state.corrected ? `with accepted corrections (${state.correctedSnapshotId})` : 'on original records'} · solver {plan.solver_status}
            </p>
          </div>
          <dl className="flex gap-8">
            <div><dt className="text-xs text-ink-3">Planned spend <LabelBadge label="DERIVED" /></dt><dd className="mt-1 text-lg font-semibold tabular-nums">{usd(plan.spend_usd, 1)}</dd></div>
            <div><dt className="text-xs text-ink-3">Schools funded</dt><dd className="mt-1 text-lg font-semibold tabular-nums">{plan.selected.length}</dd></div>
            <div><dt className="text-xs text-ink-3">Deferred</dt><dd className="mt-1 text-lg font-semibold tabular-nums">{plan.deferred_building_ids.length}</dd></div>
          </dl>
        </section>

        <section className="rounded-xl border border-line bg-surface shadow-card">
          <div role="tablist" className="flex gap-1 border-b border-line px-3">
            {([['answers', 'Public answers'], ['audit', 'Audit history'], ['eval', 'Evaluation']] as const).map(([id, label]) => (
              <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
                className={`-mb-px border-b-2 px-3 py-3 text-sm font-medium ${tab === id ? 'border-ink text-ink' : 'border-transparent text-ink-3 hover:text-ink'}`}>{label}</button>
            ))}
          </div>
          <div className="px-5 py-5">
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
            className="mt-3 inline-flex h-9 items-center rounded-lg border border-line bg-surface px-3.5 text-sm font-medium shadow-card hover:bg-canvas">Download CSV</a>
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
      <section className="rounded-xl border border-ok/25 bg-ok-bg px-5 py-4 shadow-card">
        <p className="text-sm font-semibold text-ok">Plan approved</p>
        <p className="mt-1 text-sm">By <b className="font-medium">{record.approved_by}</b> · {new Date(record.approved_at).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}</p>
        <p className="mt-1 text-sm text-ink-2">“{record.reason}”</p>
        <p className="mt-2 text-xs text-ink-3">Decision {record.id}. Any later change creates a new version that needs approval again.</p>
      </section>
    )
  }

  return (
    <section className="rounded-xl border border-line bg-surface px-5 py-5 shadow-raised">
      <h2 className="text-sm font-semibold">Approve this plan</h2>
      <p className="mt-1 text-xs leading-relaxed text-ink-2">Separate from approving evidence corrections. Your name and reason go in the audit log. Nothing is committed to a budget by this tool.</p>
      <label className="mt-4 block"><span className="text-xs font-medium text-ink-2">Approved by</span>
        <input value={by} onChange={(e) => setBy(e.target.value)} placeholder="Your name" className={`${field} h-9`} /></label>
      <label className="mt-3 block"><span className="text-xs font-medium text-ink-2">Reason</span>
        <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} placeholder="Why this plan is ready for the committee" className={`${field} resize-none py-2`} /></label>
      <Button variant="primary" className="mt-4 w-full" disabled={!ready || busy} onClick={approve}>{busy ? 'Recording…' : 'Approve plan'}</Button>
      {!ready && <p className="mt-2 text-xs text-ink-3">Add your name and a reason to approve.</p>}
      {err && <div className="mt-3"><ErrorBox error={err} /></div>}
    </section>
  )
}

// --- Public answers drafted by Grok, reviewed by staff -------------------------------------

function Answers({ portfolioId }: { portfolioId: string }) {
  const concerns = useApi<PublicConcern[]>('/api/concerns')
  const [kind, setKind] = useState<'family' | 'committee'>('family')
  const [concernId, setConcernId] = useState<string>('')
  const [run, setRun] = useState<Investigation | null>(null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<ApiError | null>(null)
  // Default to the question raised most often in public (Quincy's heat complaint in this data).
  const mostAsked = concerns.data ? [...concerns.data].sort((a, b) => b.times_raised - a.times_raised)[0] : undefined
  const concern = concerns.data?.find((c) => c.id === (concernId || mostAsked?.id))

  async function make() {
    if (!concern) return
    setBusy(true); setErr(null)
    const question = kind === 'family'
      ? `Draft a short, plain-language answer to families for this public question, citing the evidence and saying clearly what is not known: "${concern.text}"`
      : `Draft a short committee brief on this public question and what capital plan ${portfolioId} does about it, citing the evidence: "${concern.text}"`
    try {
      const r = await api.post<Investigation>('/api/agent/investigate', { question, concern_id: concern.id, building_id: concern.building_id ?? undefined, mode: 'auto' })
      setRun(r); setText(r.answer ?? '')
    } catch (e) { setErr(asError(e, '/api/agent/investigate')) } finally { setBusy(false) }
  }

  const g = run?.grounding
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="grid grid-cols-2 bg-line-soft p-0.5">
          {([['family', 'Answer to families'], ['committee', 'Committee brief']] as const).map(([k, label]) => (
            <button key={k} onClick={() => { setKind(k); setRun(null) }} aria-pressed={kind === k}
              className={`h-9 px-3 text-sm font-bold ${kind === k ? 'bg-surface text-ink' : 'text-ink-2 hover:text-ink'}`}>{label}</button>
          ))}
        </div>
        <label className="min-w-[260px] flex-1"><span className="text-xs font-bold text-ink-2">About</span>
          <select value={concern?.id ?? ''} onChange={(e) => setConcernId(e.target.value)} className={`${field} h-10`}>
            {concerns.loading && <option>Loading…</option>}
            {concerns.data?.map((c) => <option key={c.id} value={c.id}>{c.text.slice(0, 90)}{c.text.length > 90 ? '…' : ''}</option>)}
          </select></label>
        <Button variant="primary" disabled={busy || !concern} onClick={make}>{busy ? 'Grok is investigating…' : run ? 'Draft again' : 'Draft with Grok'}</Button>
      </div>
      {concerns.error && <ErrorBox error={concerns.error} onRetry={concerns.reload} />}
      {err && <ErrorBox error={err} />}

      {run && (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_300px]">
          <div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="border border-accent/40 bg-accent-50 px-2 py-0.5 font-bold text-accent">AI-assisted · staff-reviewed</span>
              <span className="border border-line px-2 py-0.5 font-semibold text-ink-2">{MODE_TEXT[run.mode] ?? run.mode} · run {run.run_id}</span>
              {g && (
                <span className={`border px-2 py-0.5 font-bold ${g.grounded ? 'border-ok/40 bg-ok-bg text-ok' : 'border-bad/40 bg-bad-bg text-bad'}`}>
                  {g.grounded ? `All ${g.numbers_checked} numbers trace to tool output` : `${g.ungrounded_numbers.length} number(s) not traced: ${g.ungrounded_numbers.join(', ')}`}
                </span>
              )}
              {run.data_modes.includes('MOCK') && <span className="border border-change-line bg-change-bg px-2 py-0.5 font-bold text-change">Used mock data</span>}
            </div>
            {!run.answer && <p className="mt-2 border-2 border-change-line bg-change-bg px-3 py-2 text-sm text-change">No draft text: this run used {MODE_TEXT[run.mode] ?? run.mode}, which gathers evidence but writes nothing. Run with a Grok API key on the server to get a draft.</p>}
            {run.status !== 'done' && <p className="mt-2 text-sm text-bad">The run ended with status “{run.status}”{run.error ? `: ${run.error}` : ''}.</p>}
            <textarea value={text} onChange={(e) => setText(e.target.value)} rows={12} aria-label="Draft text (editable)"
              className={`${field} mt-3 max-w-[75ch] py-3 text-[15px] leading-relaxed`} />
            <p className="mt-1.5 text-xs text-ink-3">Edit before sending. Not machine-translated; translations go to the language access team.{run.note ? ` ${run.note}` : ''}</p>
          </div>
          <div>
            <h3 className="text-xs font-bold text-ink-3">Evidence the agent used · {run.findings.length}</h3>
            <ol className="mt-2 space-y-2">
              {run.findings.map((c, i) => (
                <li key={c.id} className="border border-line bg-canvas px-3 py-2 text-sm">
                  <span className="mr-1.5 font-bold text-ink-3">{i + 1}</span>{c.excerpt ?? `${c.field}: ${c.value}`}
                  <span className="mt-1 flex items-center gap-2 text-xs text-ink-3"><LabelBadge label={c.label} />{c.source_id}</span>
                </li>
              ))}
              {run.findings.length === 0 && <li className="text-sm"><Unavailable>No evidence records returned</Unavailable></li>}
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
    <ol className="divide-y divide-line-soft">
      {[...audit.data].reverse().map((a) => (
        <li key={a.id} className="flex flex-wrap items-baseline gap-x-4 gap-y-1 py-2.5 text-sm">
          <span className="w-36 shrink-0 text-xs tabular-nums text-ink-3">{new Date(a.at).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}</span>
          <span className="font-medium">{a.actor}</span>
          <span className="rounded-md bg-line-soft px-1.5 py-0.5 text-xs text-ink-2">{a.action}</span>
          <span className="text-ink-2">{a.target_id}</span>
          {a.reason && <span className="text-ink-3">“{a.reason}”</span>}
        </li>
      ))}
    </ol>
  )
}

function Evaluation() {
  const ev = useApi<EvalResult>('/api/eval')
  if (ev.loading) return <Loading />
  if (ev.error) return <ErrorBox error={ev.error} onRetry={ev.reload} />
  if (!ev.data) return null
  return (
    <div>
      <table className="w-full text-sm">
        <thead><tr className="text-left text-xs text-ink-3"><th className="py-2 font-medium">Suite</th><th className="py-2 font-medium">Result</th><th className="py-2 text-right font-medium">Failures</th></tr></thead>
        <tbody className="divide-y divide-line-soft">
          {ev.data.suites.map((s) => (
            <tr key={s.name}>
              <td className="py-2.5 font-medium">{s.name}</td>
              <td className="py-2.5 tabular-nums">
                <span className={s.passed === s.total ? 'text-ok' : 'text-change'}>{s.passed}/{s.total} passed</span>
              </td>
              <td className="py-2.5 text-right tabular-nums text-ink-2">{s.failures.length}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 text-xs text-ink-3">Measured {new Date(ev.data.measured_at).toLocaleString('en-US')}. Results include failures and sample sizes; nothing here is a target.</p>
    </div>
  )
}
