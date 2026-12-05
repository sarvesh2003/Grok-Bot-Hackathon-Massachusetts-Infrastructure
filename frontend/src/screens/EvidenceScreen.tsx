// Step 1: Evidence (P4-A). One decision leads; everything else steps back behind tabs.
import { useEffect, useMemo, useState } from 'react'
import { ApiError, api, useApi } from '../api'
import { Button, Card, ConditionChip, ErrorBox, LabelBadge, Loading, StateMark, Unavailable, pct, usd } from '../components/ui'
import type { BuildingProfile, EvidenceRecord, Label, OverrideProposal, PublicConcern, ReviewRequest, SystemCondition } from '../types'

const monthYear = (d: string) => new Date(d + (d.length === 10 ? 'T12:00:00' : '')).toLocaleDateString('en-US', { month: 'short', year: 'numeric' })
const isOpen = (o: OverrideProposal) => o.status === 'proposed' || o.status === 'escalated'

export default function EvidenceScreen() {
  const buildings = useApi<BuildingProfile[]>('/api/buildings')
  const concerns = useApi<PublicConcern[]>('/api/concerns')
  const conflicts = useApi<OverrideProposal[]>('/api/conflicts')
  const [selected, setSelected] = useState<string | null>(null)

  const groups = useMemo(() => {
    const all = buildings.data ?? []
    const open = (id: string) => conflicts.data?.filter((o) => o.building_id === id && isOpen(o)).length ?? 0
    const asked = (id: string) => concerns.data?.filter((c) => c.building_id === id).reduce((n, c) => n + c.times_raised, 0) ?? 0
    const rows = all.map((b) => ({ b, open: open(b.building_id), asked: asked(b.building_id) }))
    return [
      { title: 'Needs review', rows: rows.filter((r) => r.open > 0) },
      { title: 'Asked in public', rows: rows.filter((r) => r.open === 0 && r.asked > 0) },
      { title: 'All other buildings', rows: rows.filter((r) => r.open === 0 && r.asked === 0).sort((x, y) => y.b.emergency_tickets_total - x.b.emergency_tickets_total) },
    ].filter((g) => g.rows.length)
  }, [buildings.data, concerns.data, conflicts.data])

  useEffect(() => {
    if (!selected && groups[0]?.rows[0]) setSelected(groups[0].rows[0].b.building_id)
  }, [groups, selected])

  return (
    <div className="grid grid-cols-[288px_minmax(0,1fr)] gap-6 px-6 py-6">
      <aside aria-label="Buildings" className="sticky top-[80px] self-start">
        <h2 className="px-2 pb-3 text-sm font-semibold">Buildings</h2>
        {buildings.loading && <div className="px-2"><Loading /></div>}
        {buildings.error && <ErrorBox error={buildings.error} onRetry={buildings.reload} />}
        {conflicts.error && <div className="mt-2"><ErrorBox error={conflicts.error} onRetry={conflicts.reload} /></div>}
        <div className="space-y-5">
          {groups.map((g) => (
            <section key={g.title}>
              <h3 className="px-2 pb-1.5 text-xs font-medium text-ink-3">{g.title}</h3>
              <ul className="space-y-0.5">
                {g.rows.map(({ b, open, asked }) => {
                  const on = b.building_id === selected
                  return (
                    <li key={b.building_id}>
                      <button
                        onClick={() => setSelected(b.building_id)}
                        aria-current={on ? 'true' : undefined}
                        className={`flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left transition-colors ${on ? 'bg-surface shadow-card ring-1 ring-line' : 'hover:bg-line-soft'}`}
                      >
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-sm font-medium">{b.name}</span>
                          <span className="block text-xs text-ink-3">{b.building_id} · {pct(b.utilization) ?? '—'} full</span>
                        </span>
                        {open > 0 && <span className="grid h-5 min-w-5 place-items-center rounded-full bg-change px-1.5 text-[11px] font-semibold text-white" title={`${open} open correction${open > 1 ? 's' : ''}`}>{open}</span>}
                        {!open && asked > 0 && <span className="text-xs font-medium text-ink-2" title="Times raised in public meetings">{asked}×</span>}
                      </button>
                    </li>
                  )
                })}
              </ul>
            </section>
          ))}
        </div>
      </aside>

      {selected ? (
        <BuildingDetail
          key={selected}
          id={selected}
          concerns={concerns.data?.filter((c) => c.building_id === selected) ?? []}
          overrides={conflicts.data?.filter((o) => o.building_id === selected) ?? []}
          onReviewed={conflicts.reload}
        />
      ) : (
        <Loading what="Loading buildings" />
      )}
    </div>
  )
}

// ------------------------------------------------------------------------------------

function BuildingDetail({ id, concerns, overrides, onReviewed }: { id: string; concerns: PublicConcern[]; overrides: OverrideProposal[]; onReviewed: () => void }) {
  const profile = useApi<BuildingProfile>(`/api/buildings/${encodeURIComponent(id)}`)
  const p = profile.data
  if (profile.error) return <ErrorBox error={profile.error} onRetry={profile.reload} />
  if (!p) return <Loading what="Loading building" />

  const ordered = [...overrides].sort((a, b) => Number(isOpen(b)) - Number(isOpen(a)))
  const L = (k: string): Label | undefined => p.labels[k]

  return (
    <div className="min-w-0 space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-x-8 gap-y-4 pb-1">
        <div>
          <h1 className="text-2xl font-semibold tracking-[-0.02em]">{p.name}</h1>
          <p className="mt-1 text-sm text-ink-2">
            {[p.building_id, p.neighborhood, p.year_built && `Built ${p.year_built}`, p.total_gsf && `${Math.round(p.total_gsf).toLocaleString()} sq ft`].filter(Boolean).join(' · ')}
          </p>
        </div>
        <dl className="flex gap-7">
          <Stat label="Enrolled" value={p.enrollment_sy2026?.toLocaleString()} tag={L('enrollment_sy2026')}
            note={p.shares_enrollment_with.length ? `Same count as ${p.shares_enrollment_with.join(', ')}` : undefined} />
          <Stat label="Capacity" value={p.design_capacity?.toLocaleString()} tag={L('design_capacity')} />
          <Stat label="Utilization" value={pct(p.utilization)} tag={L('utilization')} warn={p.utilization !== null && (p.utilization > 1 || p.utilization < 0.6)} />
          <Stat label="Low income" value={pct(p.low_income_pct)} tag={L('low_income_pct')} />
        </dl>
      </header>

      {ordered.map((o, i) => <ReviewCard key={o.id} o={o} system={p.systems.find((s) => s.system === o.system)} lead={i === 0} onReviewed={onReviewed} />)}

      {concerns.map((c) => (
        <Card key={c.id} title={<>Public question <span className="ml-1.5 align-middle"><LabelBadge label={c.label} /></span></>}
          right={`Raised ${c.times_raised} times · ${monthYear(c.meeting_dates[0])} – ${monthYear(c.meeting_dates[c.meeting_dates.length - 1])}`}>
          <blockquote className="max-w-[72ch] text-[15px] leading-relaxed text-ink">{c.text}</blockquote>
          <p className="mt-2 text-xs text-ink-3">Facilities subcommittee minutes · {c.source_ids.length} meetings</p>
        </Card>
      ))}

      {!ordered.length && !concerns.length && (
        <Card><p className="text-sm text-ink-2">No conflicts between sources and no public questions for this building. Nothing here needs a decision.</p></Card>
      )}

      <Details p={p} />
    </div>
  )
}

function Stat({ label, value, tag, note, warn }: { label: string; value: string | null | undefined; tag?: Label; note?: string; warn?: boolean }) {
  return (
    <div>
      <dt className="flex items-center gap-1.5 text-xs text-ink-3">{label} {tag && <LabelBadge label={tag} />}</dt>
      <dd className={`mt-1 text-lg font-semibold tabular-nums ${warn ? 'text-change' : ''}`}>{value ?? <Unavailable>n/a</Unavailable>}</dd>
      {note && <p className="text-[11px] text-ink-3">{note}</p>}
    </div>
  )
}

// ------------------------------------------------------------------------------------
// The review card: the conflict, the proposed change, the evidence, the decision.

const SOURCE_NAME: Record<string, string> = {
  system_table: 'Systems table', work_order: 'Work orders', consultant_pdf: 'Consultant report', minutes_pdf: 'Committee minutes',
  buildbps_2015: 'BuildBPS 2015', enrollment: 'DESE enrollment', capital_plan: 'Capital plan', energy: 'Energy', cost_option: 'Cost options',
}

function ReviewCard({ o, system, lead, onReviewed }: { o: OverrideProposal; system?: SystemCondition; lead: boolean; onReviewed: () => void }) {
  const open = isOpen(o)
  const ev = useApi<EvidenceRecord[]>(`/api/evidence?building_id=${encodeURIComponent(o.building_id)}&system=${encodeURIComponent(o.system)}`)
  const cited = ev.data?.filter((e) => o.evidence_ids.includes(e.id)) ?? []

  return (
    <section aria-label={`Correction: ${o.system}`} className={`overflow-hidden rounded-xl border bg-surface ${open && lead ? 'border-change-line shadow-raised' : 'border-line shadow-card'}`}>
      <header className={`flex flex-wrap items-center gap-3 px-6 py-3.5 ${open ? 'bg-change-bg' : 'bg-canvas'}`}>
        <StateMark status={o.status} />
        <h2 className="text-[15px] font-semibold">Proposed correction · {o.system}</h2>
        <span className="ml-auto text-xs text-ink-3">Proposed by the evidence check · staff decide</span>
      </header>

      <div className="grid gap-x-10 gap-y-6 px-6 py-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <div>
          <p className="text-[15px] leading-relaxed">{o.reason}</p>
          <dl className="mt-5 divide-y divide-line-soft rounded-lg border border-line">
            <div className="flex items-center justify-between gap-4 px-4 py-3">
              <dt className="text-sm text-ink-2">Condition</dt>
              <dd className="flex items-center gap-2"><ConditionChip value={o.original ? Number(o.original) : null} /><Arrow /><ConditionChip value={o.proposed_condition} /></dd>
            </div>
            {system && (
              <div className="flex items-center justify-between gap-4 px-4 py-3">
                <dt className="text-sm text-ink-2">Plan cost line</dt>
                <dd className="flex items-center gap-2 text-sm tabular-nums">
                  <span className="text-ink-2">Repair {usd(system.repair_cost_usd)}</span><Arrow />
                  <span className="font-semibold text-ink">{o.proposed_cost_line === 'replacement' ? `Replace ${usd(system.replacement_cost_usd)}` : `Repair ${usd(system.repair_cost_usd)}`}</span>
                </dd>
              </div>
            )}
          </dl>
          <p className="mt-3 text-sm leading-relaxed text-ink-2"><span className="font-medium text-ink">Uncertainty: </span>{o.uncertainty}</p>
        </div>

        <div>
          <h3 className="text-xs font-medium text-ink-3">Cited evidence · {o.evidence_ids.length}</h3>
          {ev.loading && <div className="pt-2"><Loading /></div>}
          {ev.error && <div className="pt-2"><ErrorBox error={ev.error} onRetry={ev.reload} /></div>}
          <ol className="mt-2 space-y-2">
            {cited.map((e, i) => (
              <li key={e.id} className="flex gap-3 rounded-lg border border-line-soft bg-canvas px-3.5 py-2.5">
                <span className="mt-px grid h-5 w-5 shrink-0 place-items-center rounded-full bg-surface text-[11px] font-semibold text-ink-2 ring-1 ring-line">{i + 1}</span>
                <span className="min-w-0">
                  <span className="block text-sm leading-snug">{e.excerpt ?? `${e.field}: ${e.value}`}</span>
                  <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-ink-3">
                    <LabelBadge label={e.label} /> {SOURCE_NAME[e.source_type] ?? e.source_type}{e.observed_date ? ` · ${e.observed_date}` : ''}
                    <span className="max-w-[28ch] truncate" title={`${e.source_id} ${e.page_or_key ?? ''}`}>{e.source_id}</span>
                  </span>
                </span>
              </li>
            ))}
          </ol>
        </div>
      </div>

      <Decision o={o} onReviewed={onReviewed} />
    </section>
  )
}

function Arrow() {
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" aria-label="becomes" className="shrink-0 text-ink-3">
      <path d="M2 7h9M8 3.5 11.5 7 8 10.5" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

function Decision({ o, onReviewed }: { o: OverrideProposal; onReviewed: () => void }) {
  const [reviewer, setReviewer] = useState(() => localStorage.getItem('reviewerName') ?? '')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [more, setMore] = useState(false)
  const [err, setErr] = useState<ApiError | null>(null)
  const ready = reviewer.trim().length > 1 && reason.trim().length > 3

  if (!isOpen(o)) {
    return (
      <footer className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-line px-6 py-3.5 text-sm text-ink-2">
        <StateMark status={o.status} />
        <span>by <b className="font-medium text-ink">{o.reviewer ?? 'unknown'}</b>{o.reviewed_at && ` · ${new Date(o.reviewed_at).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}`}</span>
        {o.review_reason && <span className="text-ink-3">“{o.review_reason}”</span>}
        {o.status === 'accepted' && <span className="ml-auto text-xs text-ink-3">Used by the plan from the next snapshot</span>}
      </footer>
    )
  }

  async function review(status: ReviewRequest['status']) {
    setBusy(true)
    setErr(null)
    try {
      localStorage.setItem('reviewerName', reviewer.trim())
      await api.reviewOverride(o.id, { status, reviewer: reviewer.trim(), review_reason: reason.trim() })
      onReviewed()
    } catch (e) {
      setErr(e instanceof ApiError ? e : new ApiError('review', null, String(e)))
    } finally {
      setBusy(false)
    }
  }

  return (
    <footer className="border-t border-line bg-canvas px-6 py-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="w-44">
          <span className="text-xs font-medium text-ink-2">Reviewer</span>
          <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="Your name"
            className="mt-1 h-9 w-full rounded-lg border border-line bg-surface px-3 text-sm shadow-card placeholder:text-ink-3 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20" />
        </label>
        <label className="min-w-[240px] flex-1">
          <span className="text-xs font-medium text-ink-2">Reason (recorded in the audit log)</span>
          <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Outage history matches; schedule an inspection"
            className="mt-1 h-9 w-full rounded-lg border border-line bg-surface px-3 text-sm shadow-card placeholder:text-ink-3 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20" />
        </label>
        <div className="flex items-center gap-2 pl-4">
          {more && (
            <>
              <Button variant="ghost" disabled={!ready || busy} onClick={() => review('deferred')}>Defer</Button>
              {o.status !== 'escalated' && <Button variant="ghost" disabled={!ready || busy} onClick={() => review('escalated')}>Escalate</Button>}
            </>
          )}
          <Button variant="ghost" onClick={() => setMore((m) => !m)}>{more ? 'Less' : 'More'}</Button>
          <Button variant="secondary" disabled={!ready || busy} onClick={() => review('rejected')}>Reject</Button>
          <Button variant="primary" disabled={!ready || busy} onClick={() => review('accepted')}>Accept correction</Button>
        </div>
      </div>
      {!ready && <p className="mt-2 text-xs text-ink-3">Add your name and a reason to decide. Each correction is decided on its own.</p>}
      {err && <div className="mt-3"><ErrorBox error={err} /></div>}
    </footer>
  )
}

// ------------------------------------------------------------------------------------
// Supporting detail, behind tabs.

function Details({ p }: { p: BuildingProfile }) {
  const [tab, setTab] = useState<'systems' | 'tickets' | 'buildbps'>('systems')
  const [all, setAll] = useState(false)
  const systems = [...p.systems].sort((a, b) => (b.condition ?? 0) - (a.condition ?? 0))
  const shown = all ? systems : systems.slice(0, 6)
  const tabs = [
    { id: 'systems' as const, label: 'Building systems', count: p.systems.length, tag: 'SIMULATED' as Label },
    { id: 'tickets' as const, label: 'Maintenance tickets', count: p.ticket_signals.reduce((n, t) => n + t.count, 0), tag: 'SIMULATED' as Label },
    { id: 'buildbps' as const, label: '2015 assessment', count: null, tag: 'PUBLIC' as Label },
  ]

  return (
    <section className="rounded-xl border border-line bg-surface shadow-card">
      <div role="tablist" className="flex gap-1 border-b border-line px-3">
        {tabs.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}
            className={`-mb-px flex items-center gap-2 border-b-2 px-3 py-3 text-sm font-medium transition-colors ${tab === t.id ? 'border-ink text-ink' : 'border-transparent text-ink-3 hover:text-ink'}`}>
            {t.label}
            {t.count !== null && <span className="rounded-full bg-line-soft px-1.5 text-xs tabular-nums text-ink-2">{t.count.toLocaleString()}</span>}
          </button>
        ))}
        <span className="ml-auto self-center"><LabelBadge label={tabs.find((t) => t.id === tab)!.tag} /></span>
      </div>

      {tab === 'systems' && (
        <div className="px-5 pb-4">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-ink-3">
                <th className="py-3 pr-4 font-medium">System</th><th className="py-3 pr-4 font-medium">Condition</th>
                <th className="py-3 pr-4 font-medium">Issue</th><th className="py-3 pr-4 text-right font-medium">Repair</th><th className="py-3 font-medium">Assessed</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-soft">
              {shown.map((s) => (
                <tr key={s.system} className="align-top">
                  <td className="py-2.5 pr-4"><span className="font-medium">{s.system}</span><span className="block text-xs text-ink-3">{s.system_group}{s.installed ? ` · ${s.installed}` : ''}</span></td>
                  <td className="py-2.5 pr-4"><ConditionChip value={s.condition} />{s.urgency && <span className="mt-1 block text-xs text-change">{s.urgency}</span>}</td>
                  <td className="max-w-[40ch] py-2.5 pr-4 text-ink-2">{s.deficiency ?? <Unavailable>—</Unavailable>}</td>
                  <td className="py-2.5 pr-4 text-right tabular-nums">{usd(s.repair_cost_usd) ?? <Unavailable>—</Unavailable>}</td>
                  <td className="py-2.5 text-xs text-ink-3">{s.assessed_by ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {systems.length > 6 && (
            <Button variant="ghost" className="mt-2" onClick={() => setAll((a) => !a)}>{all ? 'Show worst 6' : `Show all ${systems.length} systems`}</Button>
          )}
        </div>
      )}

      {tab === 'tickets' && (
        <ul className="divide-y divide-line-soft px-5 pb-3">
          {p.ticket_signals.length === 0 && <li className="py-4 text-sm"><Unavailable>No tickets on record</Unavailable></li>}
          {p.ticket_signals.map((t) => (
            <li key={t.pattern} className="flex items-baseline gap-4 py-2.5 text-sm">
              <span className="w-10 text-right font-semibold tabular-nums">{t.count}</span>
              <span className="flex-1">{t.pattern}</span>
              <span className="text-xs text-ink-3">{t.trade}{t.emergency_count ? ` · ${t.emergency_count} emergency` : ''}</span>
            </li>
          ))}
        </ul>
      )}

      {tab === 'buildbps' && (
        <div className="px-5 pb-5 pt-1">
          {Object.keys(p.buildbps_2015).length === 0 ? <p className="py-3 text-sm"><Unavailable>No 2015 record</Unavailable></p> : (
            <dl className="grid grid-cols-2 gap-x-10 text-sm lg:grid-cols-4">
              {Object.entries(p.buildbps_2015).map(([k, v]) => (
                <div key={k} className="py-3">
                  <dt className="text-xs capitalize text-ink-3">{k.replace(/_/g, ' ')}</dt>
                  <dd className="mt-0.5 font-medium">{v ?? <Unavailable>—</Unavailable>}</dd>
                </div>
              ))}
            </dl>
          )}
          <p className="text-xs text-ink-3">Real 2015 ratings: context for today's assessments, not a current condition.</p>
        </div>
      )}
    </section>
  )
}
