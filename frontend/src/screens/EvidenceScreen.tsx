// Screen 1: Evidence & Questions (P4-A).
// Public concerns -> building profile -> conflicts -> one-at-a-time staff review.
import { useEffect, useState, type ReactNode } from 'react'
import { ApiError, api, useApi } from '../api'
import { Card, ConditionChip, ErrorBox, LabelBadge, Loading, Unavailable, pct, usd } from '../components/ui'
import type { BuildingProfile, EvidenceRecord, OverrideProposal, PublicConcern, ReviewRequest } from '../types'

const fmtDate = (d: string) => new Date(d + (d.length === 10 ? 'T12:00:00' : '')).toLocaleDateString('en-US', { month: 'short', year: 'numeric' })

export default function EvidenceScreen() {
  const concerns = useApi<PublicConcern[]>('/api/concerns')
  const buildings = useApi<BuildingProfile[]>('/api/buildings')
  const [selected, setSelected] = useState<string | null>(null)

  // Default to the first concern's building, else the first building.
  useEffect(() => {
    if (selected) return
    const first = concerns.data?.find((c) => c.building_id)?.building_id ?? buildings.data?.[0]?.building_id
    if (first) setSelected(first)
  }, [concerns.data, buildings.data, selected])

  return (
    <div className="grid gap-6 lg:grid-cols-[360px_1fr]">
      <div className="space-y-6">
        <Card title="Public concerns" right={<span className="text-xs text-stone-400">from committee minutes</span>}>
          {concerns.loading && <Loading />}
          {concerns.error && <ErrorBox error={concerns.error} onRetry={concerns.reload} />}
          <ul className="space-y-3">
            {concerns.data?.map((c) => (
              <li key={c.id}>
                <button
                  onClick={() => c.building_id && setSelected(c.building_id)}
                  className={`w-full rounded-lg border p-3 text-left transition-colors ${selected === c.building_id ? 'border-teal-600 bg-teal-50/60' : 'border-stone-200 hover:border-stone-300'}`}
                >
                  <div className="mb-1.5 flex items-center gap-2">
                    <span className="rounded-full bg-red-600 px-2 py-0.5 text-xs font-bold text-white">Raised {c.times_raised}×</span>
                    <span className="text-xs text-stone-500">
                      {fmtDate(c.meeting_dates[0])} – {fmtDate(c.meeting_dates[c.meeting_dates.length - 1])}
                    </span>
                    <span className="ml-auto"><LabelBadge label={c.label} /></span>
                  </div>
                  <p className="text-sm leading-snug text-stone-800">{c.text}</p>
                  {c.building_id && <p className="mt-1.5 text-xs font-medium text-teal-800">{buildingName(buildings.data, c.building_id)} →</p>}
                </button>
              </li>
            ))}
          </ul>
        </Card>

        <Card title="Buildings">
          {buildings.loading && <Loading />}
          {buildings.error && <ErrorBox error={buildings.error} onRetry={buildings.reload} />}
          <ul className="-mx-1 max-h-[420px] overflow-y-auto">
            {buildings.data?.map((b) => (
              <li key={b.building_id}>
                <button
                  onClick={() => setSelected(b.building_id)}
                  className={`flex w-full items-baseline justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm ${selected === b.building_id ? 'bg-teal-50 font-semibold text-teal-900' : 'hover:bg-stone-50'}`}
                >
                  <span className="truncate">{b.name}</span>
                  <span className="shrink-0 font-mono text-xs text-stone-400">{b.building_id}</span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      <div className="min-w-0">{selected ? <BuildingDetail id={selected} /> : <Card><Loading what="Choose a concern or building" /></Card>}</div>
    </div>
  )
}

function buildingName(list: BuildingProfile[] | null, id: string) {
  return list?.find((b) => b.building_id === id)?.name ?? id
}

// ---------------------------------------------------------------------------

function BuildingDetail({ id }: { id: string }) {
  const profile = useApi<BuildingProfile>(`/api/buildings/${encodeURIComponent(id)}`)
  const conflicts = useApi<OverrideProposal[]>(`/api/conflicts?building_id=${encodeURIComponent(id)}`)
  const p = profile.data

  if (profile.loading && !p) return <Card><Loading what="Loading building" /></Card>
  if (profile.error) return <ErrorBox error={profile.error} onRetry={profile.reload} />
  if (!p) return null
  const L = (k: string) => (p.labels[k] ? <LabelBadge label={p.labels[k]} /> : null)

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-stone-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h1 className="text-2xl font-bold tracking-tight">{p.name}</h1>
          <span className="font-mono text-sm text-stone-400">{p.building_id}</span>
          <span className="text-sm text-stone-500">{[p.neighborhood, p.year_built && `built ${p.year_built}`, p.total_gsf && `${Math.round(p.total_gsf).toLocaleString()} sf`].filter(Boolean).join(' · ')}</span>
        </div>
        <dl className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-5">
          <Stat label="Enrollment SY2026" value={p.enrollment_sy2026?.toLocaleString()} badge={L('enrollment_sy2026')}
            note={p.shares_enrollment_with.length ? `shared with ${p.shares_enrollment_with.join(', ')}` : undefined} />
          <Stat label="Design capacity" value={p.design_capacity?.toLocaleString()} badge={L('design_capacity')} />
          <Stat label="Utilization" value={pct(p.utilization)} badge={L('utilization')} warn={p.utilization !== null && (p.utilization > 1 || p.utilization < 0.6)} />
          <Stat label="Low income" value={pct(p.low_income_pct)} badge={L('low_income_pct')} />
          <Stat label="Emergency tickets" value={p.emergency_tickets_total.toLocaleString()} badge={<LabelBadge label="SIMULATED" />} />
        </dl>
      </section>

      <Card
        title="Conflicts & proposed corrections"
        right={<span className="text-xs text-stone-400">staff review each one; nothing changes the plan until accepted</span>}
      >
        {conflicts.loading && !conflicts.data && <Loading what="Checking sources" />}
        {conflicts.error && <ErrorBox error={conflicts.error} onRetry={conflicts.reload} />}
        {conflicts.data?.length === 0 && <p className="text-sm text-stone-500">No conflicts found between sources for this building.</p>}
        <div className="space-y-4">
          {conflicts.data?.map((o) => <OverrideCard key={o.id} o={o} onChange={conflicts.reload} />)}
        </div>
      </Card>

      <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
        <Card title="Building systems" right={L('systems')}>
          <SystemsTable p={p} />
        </Card>
        <div className="space-y-6">
          <Card title="Maintenance ticket patterns" right={L('ticket_signals')}>
            {p.ticket_signals.length === 0 ? <Unavailable>No tickets</Unavailable> : (
              <ul className="space-y-2">
                {p.ticket_signals.map((t) => (
                  <li key={t.pattern} className="flex items-start gap-3 text-sm">
                    <span className="w-9 shrink-0 text-right font-semibold tabular-nums">{t.count}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block leading-snug">{t.pattern}</span>
                      <span className="text-xs text-stone-400">{t.trade}{t.emergency_count ? ` · ${t.emergency_count} emergency` : ''}</span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card title="BuildBPS 2015 assessment" right={L('buildbps_2015')}>
            {Object.keys(p.buildbps_2015).length === 0 ? <Unavailable>No 2015 record</Unavailable> : (
              <dl className="grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm">
                {Object.entries(p.buildbps_2015).map(([k, v]) => (
                  <div key={k} className="contents">
                    <dt className="capitalize text-stone-500">{k.replace(/_/g, ' ')}</dt>
                    <dd className="font-medium">{v ?? <Unavailable>—</Unavailable>}</dd>
                  </div>
                ))}
              </dl>
            )}
            <p className="mt-2 text-xs text-stone-400">Real 2015 ratings. Older than the 2024–25 assessments; context, not current condition.</p>
          </Card>
        </div>
      </div>
    </div>
  )
}

function Stat({ label, value, badge, note, warn }: { label: string; value: string | null | undefined; badge?: ReactNode; note?: string; warn?: boolean }) {
  return (
    <div>
      <dt className="flex items-center gap-1.5 text-xs text-stone-500">{label} {badge}</dt>
      <dd className={`mt-0.5 text-xl font-semibold tabular-nums ${warn ? 'text-orange-700' : ''}`}>{value ?? <Unavailable>n/a</Unavailable>}</dd>
      {note && <p className="text-[11px] text-stone-400">{note}</p>}
    </div>
  )
}

function SystemsTable({ p }: { p: BuildingProfile }) {
  const rows = [...p.systems].sort((a, b) => (b.condition ?? 0) - (a.condition ?? 0))
  return (
    <div className="-mx-4 overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-stone-400">
            <th className="px-4 pb-2 font-medium">System</th>
            <th className="pb-2 font-medium">Condition</th>
            <th className="pb-2 font-medium">Deficiency</th>
            <th className="pb-2 pr-4 text-right font-medium">Repair</th>
            <th className="pb-2 pr-4 font-medium">Assessed</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((s) => (
            <tr key={s.system} className="border-t border-stone-100 align-top">
              <td className="px-4 py-1.5">
                <span className="font-medium">{s.system}</span>
                <span className="block text-[11px] text-stone-400">{s.system_group}{s.installed ? ` · installed ${s.installed}` : ''}</span>
              </td>
              <td className="py-1.5"><ConditionChip value={s.condition} /></td>
              <td className="py-1.5 pr-3 text-stone-700">{s.deficiency ?? <span className="text-stone-300">—</span>}{s.urgency && <span className="block text-[11px] font-medium text-orange-700">{s.urgency}</span>}</td>
              <td className="py-1.5 pr-4 text-right tabular-nums">{usd(s.repair_cost_usd) ?? <Unavailable>—</Unavailable>}</td>
              <td className="py-1.5 pr-4 text-xs text-stone-500">{s.assessed_by ?? '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Override review: one at a time, evidence beside it, reason required.

const STATUS_STYLE: Record<OverrideProposal['status'], string> = {
  proposed: 'bg-amber-100 text-amber-900',
  escalated: 'bg-purple-100 text-purple-900',
  accepted: 'bg-emerald-100 text-emerald-900',
  rejected: 'bg-stone-200 text-stone-700',
  deferred: 'bg-sky-100 text-sky-900',
}

function OverrideCard({ o, onChange }: { o: OverrideProposal; onChange: () => void }) {
  const evidence = useApi<EvidenceRecord[]>(`/api/evidence?building_id=${encodeURIComponent(o.building_id)}&system=${encodeURIComponent(o.system)}`)
  const [reviewer, setReviewer] = useState(() => localStorage.getItem('reviewerName') ?? '')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<ApiError | null>(null)
  const open = o.status === 'proposed' || o.status === 'escalated'
  const ready = reviewer.trim().length > 1 && reason.trim().length > 3

  async function review(status: ReviewRequest['status']) {
    setBusy(true)
    setErr(null)
    try {
      localStorage.setItem('reviewerName', reviewer.trim())
      await api.reviewOverride(o.id, { status, reviewer: reviewer.trim(), review_reason: reason.trim() })
      onChange()
    } catch (e) {
      setErr(e instanceof ApiError ? e : new ApiError('review', null, String(e)))
    } finally {
      setBusy(false)
    }
  }

  return (
    <article className={`rounded-lg border ${open ? 'border-amber-300' : 'border-stone-200'} bg-white`}>
      <header className="flex flex-wrap items-center gap-2 border-b border-stone-100 px-4 py-2.5">
        <span className={`rounded px-2 py-0.5 text-xs font-bold uppercase tracking-wide ${STATUS_STYLE[o.status]}`}>{o.status}</span>
        <h3 className="font-semibold">{o.system}</h3>
        <span className="text-sm text-stone-500">
          condition <ConditionChip value={o.original ? Number(o.original) : null} /> → <ConditionChip value={o.proposed_condition} />
          {o.proposed_cost_line === 'replacement' && <span className="ml-1.5 font-medium text-stone-700">plan for replacement</span>}
        </span>
      </header>

      <div className="grid gap-4 p-4 md:grid-cols-2">
        <div className="space-y-2 text-sm">
          <p><span className="font-semibold">Why: </span>{o.reason}</p>
          <p className="rounded-md bg-stone-50 px-2.5 py-1.5 text-stone-600"><span className="font-semibold">Uncertainty: </span>{o.uncertainty}</p>
          <p className="text-xs text-stone-400">Proposed by the evidence check. The agent can propose; only staff can accept.</p>
        </div>
        <div>
          <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-stone-500">Evidence ({o.evidence_ids.length})</p>
          {evidence.loading && <Loading />}
          {evidence.error && <ErrorBox error={evidence.error} onRetry={evidence.reload} />}
          <ul className="space-y-1.5">
            {evidence.data?.filter((e) => o.evidence_ids.includes(e.id)).map((e) => (
              <li key={e.id} className="rounded-md border border-stone-100 px-2.5 py-1.5 text-sm">
                <div className="flex items-center gap-2">
                  <LabelBadge label={e.label} />
                  <span className="text-xs text-stone-500">{e.source_type.replace(/_/g, ' ')}{e.observed_date ? ` · ${e.observed_date}` : ''}</span>
                </div>
                <p className="mt-0.5 leading-snug">{e.excerpt ?? `${e.field}: ${e.value}`}</p>
                <p className="truncate font-mono text-[11px] text-stone-400" title={`${e.source_id} ${e.page_or_key ?? ''}`}>{e.source_id}{e.page_or_key ? ` · ${e.page_or_key}` : ''}</p>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {open ? (
        <footer className="space-y-2 border-t border-stone-100 bg-stone-50/60 px-4 py-3">
          <div className="flex flex-wrap gap-2">
            <input
              value={reviewer}
              onChange={(e) => setReviewer(e.target.value)}
              placeholder="Your name (staff reviewer)"
              aria-label="Reviewer name"
              className="w-56 rounded-md border border-stone-300 bg-white px-2.5 py-1.5 text-sm"
            />
            <input
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              placeholder="Reason for your decision (required)"
              aria-label="Review reason"
              className="min-w-[240px] flex-1 rounded-md border border-stone-300 bg-white px-2.5 py-1.5 text-sm"
            />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button disabled={!ready || busy} onClick={() => review('accepted')} className="rounded-md bg-teal-700 px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-40">Accept correction</button>
            <button disabled={!ready || busy} onClick={() => review('rejected')} className="rounded-md border border-stone-300 bg-white px-3 py-1.5 text-sm font-semibold disabled:opacity-40">Reject</button>
            <button disabled={!ready || busy} onClick={() => review('deferred')} className="rounded-md border border-stone-300 bg-white px-3 py-1.5 text-sm font-semibold disabled:opacity-40">Defer</button>
            {o.status !== 'escalated' && (
              <button disabled={!ready || busy} onClick={() => review('escalated')} className="rounded-md border border-stone-300 bg-white px-3 py-1.5 text-sm font-semibold disabled:opacity-40">Escalate</button>
            )}
            {!ready && <span className="text-xs text-stone-500">Enter your name and a reason to decide.</span>}
          </div>
          {err && <ErrorBox error={err} />}
        </footer>
      ) : (
        <footer className="border-t border-stone-100 px-4 py-2.5 text-sm text-stone-600">
          <span className="font-semibold capitalize">{o.status}</span> by {o.reviewer ?? 'unknown'}
          {o.reviewed_at && ` · ${new Date(o.reviewed_at).toLocaleString('en-US', { hour: 'numeric', minute: '2-digit', month: 'short', day: 'numeric' })}`}
          {o.review_reason && <span className="text-stone-500"> — “{o.review_reason}”</span>}
        </footer>
      )}
    </article>
  )
}
