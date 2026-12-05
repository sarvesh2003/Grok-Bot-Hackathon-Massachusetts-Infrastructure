// Step 1: Evidence (P4). Boston Brick + map: every school on a map, the open decision in the panel.
import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiError, api, useApi } from '../api'
import SchoolMap, { type MapSchool, type MarkerKind } from '../components/SchoolMap'
import SchoolMap3D from '../components/SchoolMap3D'
import { setSelectedBuilding, useFocus } from '../focusStore'
import { Button, ConditionChip, ErrorBox, LabelBadge, Loading, StateMark, Unavailable, pct, usd } from '../components/ui'
import type { BuildingProfile, EvidenceRecord, Label, OverrideProposal, PublicConcern, ReviewRequest, SystemCondition } from '../types'

const monthYear = (d: string) => new Date(d + (d.length === 10 ? 'T12:00:00' : '')).toLocaleDateString('en-US', { month: 'short', year: 'numeric' })
const isOpen = (o: OverrideProposal) => o.status === 'proposed' || o.status === 'escalated'
type Filter = 'open' | 'asked' | 'all'

export default function EvidenceScreen() {
  const buildings = useApi<BuildingProfile[]>('/api/buildings')
  const concerns = useApi<PublicConcern[]>('/api/concerns')
  const conflicts = useApi<OverrideProposal[]>('/api/conflicts')
  // /api/conflicts lists only open items; keep reviewed ones from the review response so the outcome stays visible.
  const [reviewed, setReviewed] = useState<Record<string, OverrideProposal>>({})
  const [selected, setSelected] = useState<string | null>(null)
  const [filter, setFilter] = useState<Filter>('all')
  const [checklistOpen, setChecklistOpen] = useState(false)
  const [view, setView] = useState<'3d' | '2d'>('3d')
  const [failed3d, setFailed3d] = useState(false)
  const onFail3d = useCallback(() => setFailed3d(true), [])

  const overrides = useMemo(() => {
    const byId = new Map((conflicts.data ?? []).map((o) => [o.id, o]))
    Object.values(reviewed).forEach((o) => byId.set(o.id, o))
    return [...byId.values()]
  }, [conflicts.data, reviewed])

  const schools: MapSchool[] = useMemo(() => (buildings.data ?? []).map((b) => {
    const open = overrides.filter((o) => o.building_id === b.building_id && isOpen(o)).length
    const asked = concerns.data?.filter((c) => c.building_id === b.building_id).reduce((n, c) => n + c.times_raised, 0) ?? 0
    const kind: MarkerKind = open ? 'open' : asked ? 'asked' : 'none'
    return { b, kind, open, asked }
  }), [buildings.data, overrides, concerns.data])

  const names = useMemo(() => new Map((buildings.data ?? []).map((b) => [b.building_id, b.name])), [buildings.data])
  const shown = schools.filter((s) => filter === 'all' || (filter === 'open' ? s.kind === 'open' : s.kind === 'asked'))
  const counts = { open: schools.filter((s) => s.kind === 'open').length, asked: schools.filter((s) => s.kind === 'asked').length }
  // Only plot coordinates inside Massachusetts; the source data has at least one sign error (BPS-022C lon +71.07).
  const inMA = (b: BuildingProfile) => b.lat != null && b.lon != null && b.lat > 41.2 && b.lat < 42.9 && b.lon > -73.6 && b.lon < -69.8
  const onMap = schools.filter((s) => inMA(s.b)).length
  const badCoords = schools.filter((s) => s.b.lat != null && s.b.lon != null && !inMA(s.b))
  const mapped = shown.filter((s) => inMA(s.b))

  // Open on the most urgent school; keep re-picking until corrections have loaded or the user picks one.
  const [userPicked, setUserPicked] = useState(false)
  useEffect(() => {
    if (userPicked || !schools.length) return
    const proposedId = overrides.find((o) => o.status === 'proposed')?.building_id
    const first = schools.find((s) => s.b.building_id === proposedId) ?? schools.find((s) => s.kind === 'open') ?? schools.find((s) => s.kind === 'asked') ?? schools[0]
    if (first.b.building_id !== selected) setSelected(first.b.building_id)
  }, [schools, overrides, selected, userPicked])

  const onSelect = useCallback((id: string) => { setUserPicked(true); setSelected(id) }, [])
  // Share the selection with the Grok agent team, and fly to the school the agents are working on.
  useEffect(() => { setSelectedBuilding(selected) }, [selected])
  const focus = useFocus().request
  useEffect(() => { if (focus) { setUserPicked(true); setSelected(focus.id) } }, [focus])
  // A review is a choice: stay on this school instead of auto-jumping to the next open one.
  const onReviewed = (o: OverrideProposal) => { setUserPicked(true); setReviewed((r) => ({ ...r, [o.id]: o })); conflicts.reload() }

  return (
    <div className="grid h-[calc(100vh-60px)] grid-cols-[minmax(0,1fr)_minmax(480px,600px)]">
      <section className="relative border-r-2 border-ink bg-[#e4e6e8]" aria-label="Schools map">
        {onMap > 0 ? (view === '3d' && !failed3d
          ? <SchoolMap3D schools={mapped} selected={selected} onSelect={onSelect} onFail={onFail3d} />
          : <SchoolMap schools={mapped} selected={selected} onSelect={onSelect} />) : (
          <NoCoordinates loading={buildings.loading} schools={shown} selected={selected} onSelect={onSelect} />
        )}

        <div className="pointer-events-none absolute inset-x-5 top-5 z-[500] flex items-start justify-between gap-3">
          <div className="pointer-events-auto border-2 border-ink bg-surface px-4 py-3 text-sm">
            <p className="text-[13px] font-bold">{schools.length || '—'} school buildings{onMap > 0 && onMap < schools.length ? ` · ${onMap} mapped` : ''}</p>
            {badCoords.length > 0 && (
              <p className="mt-1 max-w-[230px] text-xs text-accent" title={badCoords.map((s) => `${s.b.building_id}: ${s.b.lat}, ${s.b.lon}`).join(' · ')}>
                {badCoords.length} not mapped: coordinates outside Massachusetts in the source data ({badCoords.map((s) => s.b.building_id).join(', ')})
              </p>
            )}
            <ul className="mt-2 space-y-1.5">
              <li className="flex items-center gap-2"><span className="h-3.5 w-3.5 rounded-full border-2 border-white bg-accent ring-1 ring-accent" />Correction needs review</li>
              <li className="flex items-center gap-2"><span className="mx-px h-3 w-3 rotate-45 bg-ink" />Asked in public</li>
              <li className="flex items-center gap-2"><span className="h-3 w-3 rounded-full bg-[#8b959c]" />Nothing open · size = students</li>
            </ul>
          </div>
          <div className="pointer-events-auto ml-auto flex border-2 border-ink bg-surface" role="group" aria-label="Map view">
            {(['3d', '2d'] as const).map((v) => (
              <button key={v} onClick={() => setView(v)} aria-pressed={view === v} disabled={v === '3d' && failed3d}
                title={v === '3d' && failed3d ? '3D map could not load here (WebGL or network); showing 2D' : undefined}
                className={`h-10 px-3 text-sm font-bold uppercase disabled:opacity-40 ${view === v && !(v === '3d' && failed3d) ? 'bg-ink text-white' : 'text-ink hover:bg-canvas'}`}>{v}</button>
            ))}
          </div>
          <label className="pointer-events-auto flex items-center border-2 border-ink bg-surface pl-3 text-sm font-semibold">
            Go to
            <select value={selected ?? ''} onChange={(e) => onSelect(e.target.value)} className="h-10 max-w-[260px] bg-transparent px-2 font-normal focus:outline-none">
              {[...schools].sort((a, b) => a.b.name.localeCompare(b.b.name)).map((s) => <option key={s.b.building_id} value={s.b.building_id}>{s.b.name}</option>)}
            </select>
          </label>
        </div>

        <div className="absolute bottom-5 left-5 z-[600] flex gap-1.5">
          {checklistOpen && (
            <ReviewChecklist overrides={overrides} names={names} selected={selected}
              onPick={onSelect} onClose={() => setChecklistOpen(false)} />
          )}
          {([['open', `Needs review · ${counts.open}`], ['asked', `Asked in public · ${counts.asked}`], ['all', 'All schools']] as const).map(([f, label]) => (
            <button key={f} aria-pressed={filter === f}
              aria-expanded={f === 'open' ? checklistOpen : undefined}
              onClick={() => { setFilter(f); setChecklistOpen(f === 'open' ? (o) => !o || filter !== 'open' : false) }}
              className={`h-10 px-3.5 text-sm font-bold ${filter === f ? 'bg-ink text-white' : 'border-2 border-ink bg-surface text-ink hover:bg-canvas'}`}>
              {label}{f === 'open' && <span aria-hidden className="ml-1.5">{checklistOpen ? '▾' : '▴'}</span>}
            </button>
          ))}
        </div>
        {(buildings.error || conflicts.error || concerns.error) && (
          <div className="absolute bottom-20 left-5 z-[500] w-[420px] space-y-2">
            {buildings.error && <ErrorBox error={buildings.error} onRetry={buildings.reload} />}
            {conflicts.error && <ErrorBox error={conflicts.error} onRetry={conflicts.reload} />}
            {concerns.error && <ErrorBox error={concerns.error} onRetry={concerns.reload} />}
          </div>
        )}
      </section>

      <aside className="min-h-0 overflow-y-auto bg-surface">
        {selected ? (
          <BuildingPanel key={selected} id={selected}
            concerns={concerns.data?.filter((c) => c.building_id === selected) ?? []}
            overrides={overrides.filter((o) => o.building_id === selected)}
            onReviewed={onReviewed} />
        ) : <div className="p-7"><Loading what="Loading schools" /></div>}
      </aside>
    </div>
  )
}

/** Review checklist: every correction in the queue, open ones first. Picking a row opens that school; deciding stays in the panel. */
function ReviewChecklist({ overrides, names, selected, onPick, onClose }: {
  overrides: OverrideProposal[]; names: Map<string, string>; selected: string | null; onPick: (id: string) => void; onClose: () => void
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  const rows = [...overrides].sort((a, b) => Number(isOpen(b)) - Number(isOpen(a)) || (names.get(a.building_id) ?? '').localeCompare(names.get(b.building_id) ?? ''))
  const decided = rows.filter((o) => !isOpen(o)).length
  return (
    <div role="dialog" aria-label="Review checklist" className="absolute bottom-[52px] left-0 w-[400px] border-2 border-ink bg-surface">
      <div className="flex items-center justify-between border-b-2 border-ink px-4 py-3">
        <div>
          <p className="text-[15px] font-black">Review checklist</p>
          <p className="text-xs text-ink-3">{decided} of {rows.length} decided · one at a time, staff decide</p>
        </div>
        <button onClick={onClose} className="text-sm font-bold text-ink-2 hover:text-ink" aria-label="Close checklist">Close</button>
      </div>
      {rows.length === 0 ? (
        <p className="px-4 py-4 text-sm text-ink-2">Nothing waiting for review.</p>
      ) : (
        <ul className="max-h-[50vh] divide-y divide-line overflow-y-auto">
          {rows.map((o) => {
            const done = !isOpen(o)
            const on = o.building_id === selected
            return (
              <li key={o.id}>
                <button onClick={() => onPick(o.building_id)} aria-current={on ? 'true' : undefined}
                  className={`flex w-full items-center gap-3 px-4 py-3 text-left ${on ? 'bg-canvas' : 'hover:bg-canvas'}`}>
                  <span aria-hidden className={`grid h-5 w-5 shrink-0 place-items-center border-2 text-[12px] font-black ${done ? 'border-ok bg-ok text-white' : 'border-ink'}`}>{done ? '✓' : ''}</span>
                  <span className="min-w-0 flex-1">
                    <span className={`block truncate text-sm font-bold ${done ? 'text-ink-2' : ''}`}>{names.get(o.building_id) ?? o.building_id}</span>
                    <span className="block truncate text-xs text-ink-3">{o.system} · {o.building_id}</span>
                  </span>
                  <StateMark status={o.status} />
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

/** Shown until building coordinates arrive from the API: the same schools, as a list. */
function NoCoordinates({ loading, schools, selected, onSelect }: { loading: boolean; schools: MapSchool[]; selected: string | null; onSelect: (id: string) => void }) {
  const rows = [...schools].sort((a, b) => b.open - a.open || b.asked - a.asked)
  return (
    <div className="absolute inset-0 overflow-y-auto px-5 pb-20 pt-[150px]">
      <p className="mb-3 max-w-[60ch] text-sm text-ink-2">{loading ? 'Loading schools…' : 'The map appears once building coordinates are in the API. Meanwhile, every school is listed here.'}</p>
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-1.5">
        {rows.map((s) => (
          <li key={s.b.building_id}>
            <button onClick={() => onSelect(s.b.building_id)}
              className={`flex w-full items-center justify-between gap-2 px-3 py-2.5 text-left text-sm ${s.b.building_id === selected ? 'bg-ink text-white' : 'border-2 border-transparent bg-surface hover:border-ink'}`}>
              <span className="truncate font-semibold">{s.b.name}</span>
              {s.kind === 'open' && <span className="shrink-0 bg-accent px-1.5 text-xs font-bold text-white">{s.open}</span>}
              {s.kind === 'asked' && <span className={`shrink-0 text-xs font-bold ${s.b.building_id === selected ? 'text-white' : 'text-accent'}`}>{s.asked}×</span>}
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

// ------------------------------------------------------------------------------------

function BuildingPanel({ id, concerns, overrides, onReviewed }: { id: string; concerns: PublicConcern[]; overrides: OverrideProposal[]; onReviewed: (o: OverrideProposal) => void }) {
  const profile = useApi<BuildingProfile>(`/api/buildings/${encodeURIComponent(id)}`)
  const p = profile.data
  if (profile.error) return <div className="p-7"><ErrorBox error={profile.error} onRetry={profile.reload} /></div>
  if (!p) return <div className="p-7"><Loading what="Loading building" /></div>
  const ordered = [...overrides].sort((a, b) => Number(isOpen(b)) - Number(isOpen(a)))
  const L = (k: string): Label | undefined => p.labels[k]

  return (
    <div>
      <header className="border-b-2 border-ink px-7 pb-5 pt-6">
        <h1 className="text-[34px] font-black leading-none tracking-[-0.025em]">{p.name}</h1>
        <p className="mt-2 text-[15px] text-ink-2">{[p.neighborhood, p.building_id, p.year_built && `Built ${p.year_built}`].filter(Boolean).join(' · ')}</p>
        <dl className="mt-4 flex flex-wrap gap-x-8 gap-y-3">
          <Stat label="Students" value={p.enrollment_sy2026?.toLocaleString()} tag={L('enrollment_sy2026')} note={p.shares_enrollment_with.length ? `Same count as ${p.shares_enrollment_with.join(', ')}` : undefined} />
          <Stat label="Seats" value={p.design_capacity?.toLocaleString()} tag={L('design_capacity')} />
          <Stat label="Full" value={pct(p.utilization)} tag={L('utilization')} warn={p.utilization !== null && (p.utilization > 1 || p.utilization < 0.6)} />
          <Stat label="Low income" value={pct(p.low_income_pct)} tag={L('low_income_pct')} />
        </dl>
      </header>

      {ordered.map((o) => <Correction key={o.id} o={o} system={p.systems.find((s) => s.system === o.system)} systems={p.systems} onReviewed={onReviewed} />)}

      {concerns.map((c) => (
        <section key={c.id} className="grid grid-cols-[150px_minmax(0,1fr)] border-b-2 border-ink">
          <div className="bg-ink px-5 py-5 text-white">
            <div className="text-[64px] font-black leading-[0.9] tracking-[-0.04em]">{c.times_raised}×</div>
            <p className="mt-2 text-sm font-semibold leading-snug">asked in public</p>
          </div>
          <div className="px-6 py-5">
            <h2 className="text-lg font-extrabold leading-tight">Public question <span className="ml-1 align-middle"><LabelBadge label={c.label} /></span></h2>
            <p className="mt-2 text-[15px] leading-relaxed">{c.text}</p>
            <p className="mt-2 text-xs text-ink-3">Facilities subcommittee · {monthYear(c.meeting_dates[0])} – {monthYear(c.meeting_dates[c.meeting_dates.length - 1])}</p>
          </div>
        </section>
      ))}

      {!ordered.length && !concerns.length && (
        <p className="border-b-2 border-ink px-7 py-6 text-[15px] text-ink-2">No conflicts between sources and no public questions for this building. Nothing here needs a decision.</p>
      )}

      <Details p={p} />
    </div>
  )
}

function Stat({ label, value, tag, note, warn }: { label: string; value: string | null | undefined; tag?: Label; note?: string; warn?: boolean }) {
  return (
    <div>
      <dt className="flex items-center gap-1.5 text-[13px] text-ink-2">{label} {tag && <LabelBadge label={tag} />}</dt>
      <dd className={`mt-0.5 text-[26px] font-extrabold tabular-nums leading-tight ${warn ? 'text-accent' : ''}`}>{value ?? <Unavailable>n/a</Unavailable>}</dd>
      {note && <p className="text-xs text-ink-3">{note}</p>}
    </div>
  )
}

// ------------------------------------------------------------------------------------
// One correction: the headline number, the change, the evidence, the decision.

const SOURCE_NAME: Record<string, string> = {
  system_table: 'systems table', work_order: 'work orders', consultant_pdf: 'consultant report', minutes_pdf: 'committee minutes',
  buildbps_2015: 'BuildBPS 2015', enrollment: 'DESE enrollment', capital_plan: 'capital plan', energy: 'energy', cost_option: 'cost options',
}

function Correction({ o, system, systems, onReviewed }: { o: OverrideProposal; system?: SystemCondition; systems: SystemCondition[]; onReviewed: (o: OverrideProposal) => void }) {
  const ev = useApi<EvidenceRecord[]>(`/api/evidence?building_id=${encodeURIComponent(o.building_id)}&system=${encodeURIComponent(o.system)}`)
  const cited = ev.data?.filter((e) => o.evidence_ids.includes(e.id)) ?? []
  // The headline is the strongest counted signal: the work-order count when one is cited.
  const tickets = cited.find((e) => e.source_type === 'work_order' && e.value && /^\d+$/.test(e.value))
  const replace = o.proposed_cost_line === 'replacement'

  return (
    <section aria-label={`Correction: ${o.system}`} className="border-b-2 border-ink">
      <div className="grid grid-cols-[170px_minmax(0,1fr)]">
        <div className="flex flex-col justify-between bg-ink px-5 py-5 text-white">
          {tickets ? (
            <div>
              <div className="text-[72px] font-black leading-[0.88] tracking-[-0.045em]">{Number(tickets.value).toLocaleString()}</div>
              <p className="mt-2 text-[15px] font-semibold leading-snug">{o.system.split(' /')[0].toLowerCase()} work orders on record, all years{o.original ? `, for a rating of ${o.original}/5` : ''}</p>
            </div>
          ) : (
            <p className="text-[15px] font-semibold leading-snug">Sources disagree on this system</p>
          )}
          {tickets && <p className="mt-3 text-xs text-[#c3cbd1]">Work orders · {tickets.label === 'SIMULATED' ? 'simulated' : tickets.label.toLowerCase()}</p>}
        </div>
        <div className="space-y-3 px-6 py-5">
          <div className="flex flex-wrap items-center gap-2"><StateMark status={o.status} /><span className="text-xs text-ink-3">Proposed by the evidence check · staff decide</span></div>
          <h2 className="text-xl font-extrabold leading-tight tracking-[-0.01em]">
            {o.status === 'escalated'
              ? `Sources disagree: ${o.system.split(' /')[0]}`
              : replace ? `Proposed correction: plan to replace the ${o.system.split(' /')[0].toLowerCase()}` : `Proposed correction: ${o.system}`}
          </h2>
          <div className="flex flex-wrap gap-2">
            <span className="inline-flex items-center gap-2 border-2 border-ink px-2.5 py-1.5 text-sm font-semibold">
              {o.status === 'escalated' ? (
                <><span className="text-xs font-normal text-ink-2">Record</span><ConditionChip value={o.original ? Number(o.original) : null} /><span className="text-ink-3">vs</span><span className="text-xs font-normal text-ink-2">Other sources</span><ConditionChip value={o.proposed_condition} /></>
              ) : (
                <><ConditionChip value={o.original ? Number(o.original) : null} /> → <ConditionChip value={o.proposed_condition} /></>
              )}
            </span>
            {system && replace && (
              <span className="border-2 border-ink px-2.5 py-1.5 text-sm font-semibold tabular-nums">
                Repair {usd(system.repair_cost_usd)} → {replace ? <span className="text-accent">Replace {usd(system.replacement_cost_usd)}</span> : `Repair ${usd(system.repair_cost_usd)}`}
              </span>
            )}
          </div>
        </div>
      </div>

      <div className="px-7 py-5">
        {ev.loading && <Loading />}
        {ev.error && <ErrorBox error={ev.error} onRetry={ev.reload} />}
        {cited.length > 0 && <SourceCompare o={o} cited={cited} />}
      </div>

      <Decision o={o} onReviewed={onReviewed} />

      <div className="px-7 py-5">
        <p className="text-sm text-ink-2"><b className="font-semibold text-ink">Uncertainty: </b>{o.uncertainty}</p>
        <Reason text={o.reason} />
        {systems.length > 0 && <SystemsSchematic systems={systems} highlight={o.system} proposed={o.proposed_condition} />}
      </div>
    </section>
  )
}

// A labeled schematic by system group (roof at the top, site at the bottom). Not a floor plan: the data has no locations.
const GROUP_ORDER = ['Envelope', 'Conveying', 'Accessibility', 'Electrical', 'Life safety', 'Security', 'Plumbing', 'HVAC', 'Site']
const COND_FILL: Record<number, string> = { 1: '#ffffff', 2: '#ffffff', 3: '#e6e9eb', 4: '#f0c9bf', 5: '#8f2d1f' }

function SystemsSchematic({ systems, highlight, proposed }: { systems: SystemCondition[]; highlight: string; proposed: number | null }) {
  const groups = GROUP_ORDER.map((g) => ({ g, items: systems.filter((s) => s.system_group === g) })).filter((x) => x.items.length)
  const other = systems.filter((s) => !GROUP_ORDER.includes(s.system_group))
  if (other.length) groups.push({ g: 'Other', items: other })
  return (
    <figure className="mt-4">
      <div className="border-2 border-ink">
        <div className="h-3 border-b-2 border-ink bg-[repeating-linear-gradient(135deg,#1e2a33_0_2px,transparent_2px_7px)]" aria-hidden />
        {groups.map(({ g, items }) => (
          <div key={g} className="grid grid-cols-[92px_minmax(0,1fr)] border-b border-line last:border-b-0">
            <span className="border-r border-line px-2 py-1.5 text-[11px] font-bold uppercase tracking-[0.04em] text-ink-2">{g}</span>
            <div className="flex flex-wrap gap-1 p-1">
              {items.map((s) => {
                const hit = s.system === highlight
                const c = hit ? (proposed ?? s.condition ?? 0) : s.condition ?? 0
                return (
                  <span key={s.system} title={`${s.system}: condition ${s.condition ?? 'n/a'}/5${hit ? ` → proposed ${proposed}/5` : ''}`}
                    className={`px-1.5 py-0.5 text-[11px] leading-4 ${hit ? 'font-bold text-white ring-2 ring-ink ring-offset-1' : c >= 5 ? 'font-semibold text-white' : 'text-ink'}`}
                    style={{ background: COND_FILL[c] ?? '#ffffff', border: hit ? 'none' : '1px solid #c9cfd4' }}>
                    {hit && '▲ '}{s.system.split(' /')[0].split(' (')[0]}
                  </span>
                )
              })}
            </div>
          </div>
        ))}
      </div>
      <figcaption className="mt-1.5 text-xs text-ink-3">Systems grouped from roof to site; shade = condition, ▲ = the corrected system. A schematic, not a floor plan: the data has no locations inside the building.</figcaption>
    </figure>
  )
}

/** The evidence check's full reasoning, kept verbatim for the audit trail; collapsed because the comparison above says the same thing. */
function Reason({ text }: { text: string }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="mt-2">
      <button onClick={() => setOpen((v) => !v)} aria-expanded={open} className="text-sm font-bold text-accent underline underline-offset-4">
        {open ? 'Hide the full reasoning' : 'Show the full reasoning (audit text)'}
      </button>
      {open && <p className="mt-2 border-l-2 border-line pl-3 text-sm leading-relaxed text-ink-2">{text}</p>}
    </div>
  )
}

// --- Where the sources disagree: the record on the left, everything that contradicts it on the right ------

const dateIn = (s: string) => s.match(/\d{4}-\d{2}-\d{2}/)?.[0] ?? null
const shortDate = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
/** "1998.0" → "1998": the PDF parser prints years as floats. Formatting only. */
const tidy = (v: string) => v.replace(/\b(\d{4})\.0\b/g, '$1').trim()

/** Consultant excerpt "System: Roof | Installed / replaced: 1998.0 | Rating (1-5): 4 | …" → key/value pairs. */
function pdfPairs(excerpt: string): [string, string][] {
  return excerpt.split(' | ').map((p): [string, string] => { const i = p.indexOf(': '); return i < 0 ? ['', tidy(p)] : [p.slice(0, i), tidy(p.slice(i + 2))] })
    .filter(([k]) => k && k !== 'System')
}

function SourceCompare({ o, cited }: { o: OverrideProposal; cited: EvidenceRecord[] }) {
  const record = cited.find((e) => e.source_type === 'system_table')
  const others = cited.filter((e) => e !== record)
  // One card per consultant report, and one per distinct minutes quote (with every meeting it was said at).
  const pdfs = new Map<string, EvidenceRecord>()
  const quotes = new Map<string, { e: EvidenceRecord; dates: string[] }>()
  const singles: EvidenceRecord[] = []
  for (const e of others) {
    if (e.source_type === 'consultant_pdf') { if (!pdfs.has(e.source_id)) pdfs.set(e.source_id, e) }
    else if (e.source_type === 'minutes_pdf' && e.excerpt) {
      const q = quotes.get(e.excerpt) ?? { e, dates: [] }
      const d = dateIn(e.source_id); if (d && !q.dates.includes(d)) q.dates.push(d)
      quotes.set(e.excerpt, q)
    } else singles.push(e)
  }
  const escalated = o.status === 'escalated'
  const head = 'border-b-2 border-ink px-4 py-2 text-xs font-bold uppercase tracking-[0.04em]'
  const srcLine = (e: EvidenceRecord, extra?: string) => (
    <p className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-ink-3">
      <span>{SOURCE_NAME[e.source_type] ?? e.source_type}{extra ? ` · ${extra}` : ''}</span><LabelBadge label={e.label} />
    </p>
  )

  return (
    <div className="border-2 border-ink">
      <div className="grid grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)] divide-x-2 divide-ink">
        <div>
          <p className={`${head} bg-canvas text-ink-2`}>What the record says</p>
          <div className="px-4 py-3">
            {record ? (
              <>
                <p className="text-sm font-bold">{o.system.split(' /')[0]}</p>
                <div className="mt-1.5"><ConditionChip value={record.value && /^\d$/.test(record.value) ? Number(record.value) : null} /></div>
                <p className="mt-2 text-sm leading-snug text-ink-2">{record.excerpt}</p>
                {srcLine(record)}
              </>
            ) : <p className="text-sm"><Unavailable>No systems-table row cited</Unavailable></p>}
          </div>
        </div>
        <div>
          <p className={`${head} bg-change-bg text-accent`}>What the other sources say · {pdfs.size + quotes.size + singles.length}</p>
          <ul className="divide-y divide-line">
            {[...pdfs.values()].map((e) => {
              const d = dateIn(e.source_id)
              return (
                <li key={e.id} className="px-4 py-3">
                  <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm">
                    {pdfPairs(e.excerpt ?? '').map(([k, v]) => (
                      <div key={k} className="contents"><dt className="text-ink-3">{k}</dt><dd className="font-semibold">{v}</dd></div>
                    ))}
                  </dl>
                  {srcLine(e, `${d ? shortDate(d) : e.source_id}${e.page_or_key ? `, ${e.page_or_key}` : ''}`)}
                </li>
              )
            })}
            {singles.map((e) => (
              <li key={e.id} className="px-4 py-3">
                <p className="text-sm leading-snug">{e.source_type === 'work_order' && e.excerpt ? e.excerpt.split('; top patterns')[0] : e.excerpt ?? `${e.field}: ${e.value}`}</p>
                {srcLine(e)}
              </li>
            ))}
            {[...quotes.values()].map(({ e, dates }) => (
              <li key={e.id} className="px-4 py-3">
                <p className="text-sm leading-snug">“{e.excerpt}”</p>
                {srcLine(e, dates.length > 1 ? `raised at ${dates.length} meetings: ${dates.sort().map(shortDate).join(', ')}` : dates[0] ? shortDate(dates[0]) : e.source_id)}
              </li>
            ))}
          </ul>
        </div>
      </div>
      <p className={`border-t-2 border-ink px-4 py-2.5 text-sm font-semibold ${escalated ? 'bg-change-bg text-accent' : 'bg-canvas'}`}>
        {escalated
          ? 'The system does not pick a source. Staff confirm which is current before the plan relies on it.'
          : `Proposed: plan on condition ${o.proposed_condition ?? 'n/a'}/5${o.proposed_cost_line === 'replacement' ? ' with the replacement cost line' : ''}. Staff decide.`}
      </p>
    </div>
  )
}

function Decision({ o, onReviewed }: { o: OverrideProposal; onReviewed: (o: OverrideProposal) => void }) {
  const [reviewer, setReviewer] = useState(() => localStorage.getItem('reviewerName') ?? '')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<ApiError | null>(null)
  const ready = reviewer.trim().length > 1 && reason.trim().length > 3

  if (!isOpen(o)) {
    return (
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-y-2 border-ink bg-canvas px-7 py-4 text-sm">
        <StateMark status={o.status} />
        <span>by <b className="font-bold">{o.reviewer ?? 'unknown'}</b>{o.reviewed_at && ` · ${new Date(o.reviewed_at).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })}`}</span>
        {o.review_reason && <span className="text-ink-2">“{o.review_reason}”</span>}
        {o.status === 'accepted' && <a href="#/plan" className="ml-auto font-bold text-accent underline underline-offset-4">Compare plans →</a>}
      </div>
    )
  }

  async function review(status: ReviewRequest['status'], why = reason.trim()) {
    setBusy(true); setErr(null)
    try {
      localStorage.setItem('reviewerName', reviewer.trim())
      onReviewed(await api.reviewOverride(o.id, { status, reviewer: reviewer.trim(), review_reason: why }))
    } catch (e) {
      setErr(e instanceof ApiError ? e : new ApiError('review', null, String(e)))
    } finally { setBusy(false) }
  }

  const field = 'mt-1.5 h-11 w-full border-2 border-ink bg-surface px-3 text-[15px] font-normal placeholder:text-ink-3 focus:outline-none focus:ring-2 focus:ring-accent/30'
  return (
    <div className="space-y-3 border-y-2 border-ink bg-canvas px-7 py-5">
      <div className="grid grid-cols-[180px_minmax(0,1fr)] gap-3">
        <label className="text-[13px] font-bold">Reviewer<input value={reviewer} onChange={(e) => setReviewer(e.target.value)} placeholder="Your name" className={field} /></label>
        <label className="text-[13px] font-bold">Reason (goes in the audit log)<input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Outage history matches; schedule an inspection" className={field} /></label>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary" className="min-w-[200px] flex-1" disabled={!ready || busy} onClick={() => review('accepted')}>Accept correction</Button>
        <Button variant="secondary" disabled={!ready || busy} onClick={() => review('rejected')}>Reject</Button>
        <Button variant="ghost" disabled={!ready || busy} onClick={() => review('deferred')}>Defer</Button>
        {o.status !== 'escalated' && <Button variant="ghost" disabled={!ready || busy} onClick={() => review('escalated')}>Escalate</Button>}
      </div>
      {!ready && <p className="text-xs text-ink-3">Add your name and a reason. Each correction is decided on its own.</p>}
      {err && err.status === 409 ? (
        // Governance allows one accepted correction per building and system (e.g. an agent proposal and the evidence check both found the boiler).
        <div role="alert" className="border-2 border-accent bg-change-bg px-4 py-3 text-sm">
          <p className="font-bold text-accent">Already decided for this system</p>
          <p className="mt-1 text-ink">{err.message}</p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Button variant="secondary" disabled={busy || reviewer.trim().length < 2}
              onClick={() => review('rejected', `Duplicate: another correction for ${o.system} is already accepted. ${err.message}`.slice(0, 480))}>
              Reject as duplicate
            </Button>
            {reviewer.trim().length < 2 && <span className="text-xs text-ink-3">Add your name first.</span>}
          </div>
        </div>
      ) : err && <ErrorBox error={err} />}
    </div>
  )
}

// ------------------------------------------------------------------------------------

function Details({ p }: { p: BuildingProfile }) {
  const [tab, setTab] = useState<'systems' | 'tickets' | 'buildbps'>('systems')
  const [all, setAll] = useState(false)
  const systems = [...p.systems].sort((a, b) => (b.condition ?? 0) - (a.condition ?? 0))
  const shown = all ? systems : systems.slice(0, 6)
  const tabs = [
    { id: 'systems' as const, label: `Systems · ${p.systems.length}`, tag: 'SIMULATED' as Label },
    { id: 'tickets' as const, label: `Tickets · ${p.ticket_signals.reduce((n, t) => n + t.count, 0).toLocaleString()}`, tag: 'SIMULATED' as Label },
    { id: 'buildbps' as const, label: '2015 assessment', tag: 'PUBLIC' as Label },
  ]
  return (
    <section className="px-7 py-5">
      <div role="tablist" className="flex items-center gap-1 border-b-2 border-ink">
        {tabs.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)}
            className={`px-3 py-2.5 text-sm font-bold ${tab === t.id ? 'bg-ink text-white' : 'text-ink-2 hover:text-ink'}`}>{t.label}</button>
        ))}
        <span className="ml-auto"><LabelBadge label={tabs.find((t) => t.id === tab)!.tag} /></span>
      </div>
      {tab === 'systems' && (
        <>
          <table className="w-full text-sm">
            <tbody className="divide-y divide-line">
              {shown.map((s) => (
                <tr key={s.system} className="align-top">
                  <td className="py-2.5 pr-3"><span className="font-semibold">{s.system}</span>{s.deficiency && <span className="block text-[13px] text-ink-2">{s.deficiency}</span>}</td>
                  <td className="py-2.5 pr-3"><ConditionChip value={s.condition} /></td>
                  <td className="py-2.5 text-right tabular-nums">{usd(s.repair_cost_usd) ?? <Unavailable>—</Unavailable>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {systems.length > 6 && <Button variant="ghost" className="mt-1 px-0" onClick={() => setAll((a) => !a)}>{all ? 'Show worst 6' : `Show all ${systems.length} systems`}</Button>}
        </>
      )}
      {tab === 'tickets' && (
        <ul className="divide-y divide-line">
          {p.ticket_signals.length === 0 && <li className="py-3 text-sm"><Unavailable>No tickets on record</Unavailable></li>}
          {p.ticket_signals.map((t) => (
            <li key={t.pattern} className="flex items-baseline gap-4 py-2.5 text-sm">
              <span className="w-10 text-right font-extrabold tabular-nums">{t.count}</span><span className="flex-1">{t.pattern}</span>
              <span className="text-xs text-ink-3">{t.emergency_count ? `${t.emergency_count} emergency` : t.trade}</span>
            </li>
          ))}
        </ul>
      )}
      {tab === 'buildbps' && (
        <>
          {Object.keys(p.buildbps_2015).length === 0 ? <p className="py-3 text-sm"><Unavailable>No 2015 record</Unavailable></p> : (
            <dl className="grid grid-cols-2 gap-x-8 text-sm">
              {Object.entries(p.buildbps_2015).map(([k, v]) => (
                <div key={k} className="border-b border-line py-2.5"><dt className="text-xs capitalize text-ink-3">{k.replace(/_/g, ' ')}</dt><dd className="font-bold">{v ?? <Unavailable>—</Unavailable>}</dd></div>
              ))}
            </dl>
          )}
          <p className="mt-2 text-xs text-ink-3">Real 2015 ratings: context for today's assessments, not a current condition.</p>
        </>
      )}
    </section>
  )
}
