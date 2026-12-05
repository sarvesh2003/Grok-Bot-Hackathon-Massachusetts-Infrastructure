// Grok agent team drawer. Answer first, then how the team got there, in plain words.
// A lead Grok splits the question, three specialists look up the records in parallel through our tools, the lead
// writes one answer, and code checks every number and citation. Read-only: no agent can change or approve anything.
import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react'
import { ApiError, api } from '../api'
import { requestFocus, useFocus } from '../focusStore'
import { Button } from './ui'

interface Step { tool: string; input: Record<string, unknown>; output_summary: string; ms: number; ok: boolean }
interface Grounding { numbers_checked: number; ungrounded_numbers: string[]; citations: string[]; unknown_citations: string[]; grounded: boolean }
interface Lane {
  key: string; title: string; kind: 'lead' | 'specialist' | 'auditor'
  status: 'waiting' | 'running' | 'done' | 'skipped' | 'error'
  task: string | null; steps: Step[]; answer: string | null; grounding: Grounding | null
  model_calls: number; tool_calls: number; error: string | null
}
interface Team {
  id: string; question: string; building_id: string | null; mode: 'grok_api' | 'grok_bot' | 'manual'; model: string | null
  status: 'running' | 'done' | 'error'; plan: string | null; lanes: Lane[]; briefing: string | null
  grounding: Grounding | null; note: string | null; error: string | null; model_calls: number; tool_calls: number
  started_at: string; finished_at: string | null
}

const PRESETS: [string, string][] = [
  ['Is TechBoston’s boiler really Good?', "TechBoston's boiler is rated Good. Is that right, and what does it change in the $900M plan?"],
  ['Why are Quincy parents asking about heat?', 'Parents at Quincy Elementary keep asking about heat. What does the evidence say, and is Quincy in the plan?'],
  ['Could O’Bryant be funded?', "O'Bryant is overcrowded. Is it funded, and what would funding it displace?"],
]

const WHO: Record<string, { name: string; does: string }> = {
  evidence: { name: 'Evidence Investigator', does: 'Compares the records: system ratings, repair tickets, the 2015 assessment, meeting minutes.' },
  community: { name: 'Community Voice', does: 'Finds what families and staff asked at school committee meetings.' },
  planner: { name: 'Capital Planner', does: 'Runs the $900M plan and shows what would change.' },
}

const at = (a: Record<string, unknown>) => (a.building_id ? ` for ${a.building_id}` : '')
const VERB: Record<string, (a: Record<string, unknown>) => string> = {
  list_buildings: () => 'Looked up the list of school buildings',
  get_building_profile: (a) => `Read the building profile${at(a)}`,
  get_evidence: (a) => `Read the evidence records${at(a)}${a.system ? ` (${a.system})` : ''}`,
  find_conflicts: (a) => `Checked whether the sources contradict each other${at(a)}`,
  get_public_concerns: (a) => `Read questions raised at committee meetings${at(a)}`,
  list_snapshots: () => 'Listed the plan versions (original and corrected)',
  get_options: (a) => `Priced the repair, renovate and replace options${at(a)}`,
  optimize_portfolio: (a) => `Ran the $900M capital plan${a.snapshot_id === 'snap-raw' ? ' on the original data' : a.snapshot_id ? ' on the corrected data' : ''}`,
  compare_portfolios: () => 'Compared two plans side by side',
  counterfactual: () => 'Tested “why not this school?” by forcing it into the plan',
  check_existing_projects: (a) => `Checked projects already in the FY27 plan${at(a)}`,
  get_calculation: () => 'Opened the formula behind a number',
}
const stepText = (s: Step) => (VERB[s.tool] ?? (() => s.tool))(s.input)
const preview = (t: string) => t.replace(/\*\*/g, '').replace(/\s*\[[^\]]+\]/g, '').replace(/\s+/g, ' ').trim()

type Phase = 'todo' | 'now' | 'done'

export default function AgentTeam({ open, onClose }: { open: boolean; onClose: () => void }) {
  const selected = useFocus().selected
  const [question, setQuestion] = useState(PRESETS[0][1])
  const [team, setTeam] = useState<Team | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [showHow, setShowHow] = useState(true)
  const focused = useRef<string | null>(null)

  // Poll the live state while the team works.
  useEffect(() => {
    if (!team || team.status !== 'running') return
    const t = window.setTimeout(async () => {
      try { setTeam(await api.get<Team>(`/api/agent/orchestrations/${team.id}`)) }
      catch (e) { setError(e instanceof ApiError ? e.message : String(e)) }
    }, 600)
    return () => window.clearTimeout(t)
  }, [team])

  // The map follows the team: fly to the school the lead resolved.
  useEffect(() => {
    const id = team?.building_id
    if (id && focused.current !== `${team.id}:${id}`) { focused.current = `${team.id}:${id}`; requestFocus(id) }
  }, [team])

  const run = async () => {
    setBusy(true); setError(null); setTeam(null); setShowHow(true)
    try { setTeam(await api.post<Team>('/api/agent/orchestrate', { question, building_id: null, mode: 'auto' })) }
    catch (e) { setError(e instanceof ApiError ? e.message : String(e)) }
    finally { setBusy(false) }
  }

  const running = busy || team?.status === 'running'
  const specialists = team?.lanes.filter((l) => l.kind === 'specialist') ?? []
  const working = specialists.filter((l) => l.status !== 'skipped')
  const finished = working.filter((l) => l.status === 'done' || l.status === 'error')
  const auditor = team?.lanes.find((l) => l.kind === 'auditor')
  const secs = team ? Math.max(0, ((team.finished_at ? Date.parse(team.finished_at) : Date.now()) - Date.parse(team.started_at)) / 1000) : 0
  const lookups = specialists.reduce((n, l) => n + l.steps.length, 0)

  // Four plain phases, derived from the live state.
  const planned = !!team?.plan
  const investigated = planned && working.length > 0 && finished.length === working.length
  const written = !!team?.briefing || team?.status === 'done'
  const checked = auditor?.status === 'done'
  const phases: [string, Phase][] = team ? [
    ['Plan', planned ? 'done' : 'now'],
    ['Investigate', investigated ? 'done' : planned ? 'now' : 'todo'],
    ['Write', written ? 'done' : investigated ? 'now' : 'todo'],
    ['Check', checked ? 'done' : written ? 'now' : 'todo'],
  ] : []
  const status = !team ? '' : team.status === 'error' ? 'The team stopped with an error.'
    : !planned ? 'The lead Grok is reading your question and deciding who to ask…'
      : !investigated ? `${working.length} specialist Grok${working.length === 1 ? ' is' : 's are'} looking up the records at the same time (${finished.length} of ${working.length} done)…`
        : !written ? 'The lead Grok is writing one answer from their findings…'
          : !checked ? 'Checking every number and source against the data…'
            : `Done in ${secs.toFixed(1)} s: ${lookups} lookups by ${working.length} specialists.`

  return (
    <aside
      aria-label="Grok agent team"
      aria-hidden={!open}
      className={`fixed bottom-0 right-0 top-[60px] z-[1050] flex w-[min(680px,100vw)] flex-col border-l-2 border-ink bg-canvas transition-transform duration-200 ${open ? 'translate-x-0' : 'pointer-events-none translate-x-full'}`}
    >
      <div className="flex items-start gap-4 border-b-2 border-ink bg-ink px-6 py-4 text-white">
        <div className="min-w-0 flex-1">
          <p className="text-[18px] font-black tracking-[-0.01em]">Ask the Grok agents</p>
          <p className="mt-0.5 text-[13.5px] leading-snug text-white/80">Ask about a school. A team of Grok agents looks it up in the records and writes one answer you can check. They can read; they can’t change or approve anything.</p>
        </div>
        <button type="button" onClick={onClose} className="h-9 px-3 text-sm font-bold text-white/80 hover:bg-white/10 hover:text-white">Close</button>
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-5">
        <label htmlFor="team-q" className="text-[13px] font-bold">Your question</label>
        <textarea
          id="team-q" value={question} onChange={(e) => setQuestion(e.target.value)} rows={2}
          className="mt-1.5 w-full resize-none border-2 border-ink bg-surface px-3 py-2 text-[15px] leading-snug outline-none focus:border-accent"
        />
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <span className="text-[12px] text-ink-3">Try:</span>
          {PRESETS.map(([label, q]) => (
            <button key={label} type="button" onClick={() => setQuestion(q)}
              className={`border px-2 py-1 text-left text-[12px] ${question === q ? 'border-accent bg-accent-50 text-accent' : 'border-line bg-surface text-ink-2 hover:border-ink'}`}>
              {label}
            </button>
          ))}
        </div>
        <div className="mt-3 flex items-center gap-3">
          <Button variant="primary" onClick={run} disabled={running || !question.trim()}>
            {running ? 'Agents working…' : 'Ask the agents'}
          </Button>
          {selected && !team && <span className="text-[12px] text-ink-3">The lead picks the school from your question (map: {selected}).</span>}
        </div>
        {error && <p className="mt-3 border-2 border-bad bg-bad-bg px-3 py-2 text-sm text-bad">{error}</p>}

        {!team && !busy && <HowItWorks />}

        {team && (
          <div className="mt-5">
            {/* Progress: four plain phases */}
            <ol className="grid grid-cols-4 gap-1.5" aria-label="Progress">
              {phases.map(([label, p], i) => (
                <li key={label} className={`border-t-4 pt-1.5 text-[12px] font-bold ${p === 'done' ? 'border-ok text-ok' : p === 'now' ? 'animate-pulse border-accent text-accent' : 'border-line text-ink-3'}`}>
                  {i + 1}. {label}{p === 'done' ? ' ✓' : ''}
                </li>
              ))}
            </ol>
            <p className="mt-2 text-[13.5px] text-ink-2" aria-live="polite">{status}</p>

            {/* The answer, first */}
            <section className="mt-4 border-2 border-accent bg-surface px-5 py-4">
              <p className="text-[12px] font-bold uppercase tracking-[0.06em] text-accent">Answer for staff</p>
              {team.briefing ? (
                <>
                  <div className="mt-2"><Prose text={team.briefing} /></div>
                  {team.grounding ? <GroundingMark g={team.grounding} /> : team.status === 'running' && <Pulse text="Checking numbers and sources" />}
                  {team.note && <p className="mt-2 text-[12px] font-bold text-sim">{team.note}</p>}
                  <p className="mt-2 text-[11.5px] text-ink-3">AI-assisted, staff-reviewed. Grok wrote the words; every number comes from our data. Staff decide.</p>
                </>
              ) : team.status === 'running' ? (
                <div className="mt-2"><Pulse text="The answer appears here when the team is done" /></div>
              ) : (
                <p className="mt-2 text-[13px] text-ink-2">{team.note ?? team.error ?? 'No answer was written.'}</p>
              )}
            </section>

            {/* How the team got there */}
            <div className="mt-5">
              <button type="button" onClick={() => setShowHow((s) => !s)} className="flex w-full items-center justify-between border-b-2 border-ink pb-1.5 text-left">
                <span className="text-[13px] font-black uppercase tracking-[0.06em]">How the team got this answer</span>
                <span className="text-[12px] font-bold text-ink-2">{showHow ? 'Hide' : 'Show'}</span>
              </button>
              {showHow && (
                <div className="mt-3 space-y-2.5">
                  <Row n={1} who="Lead Grok" what="Read the question and split it up">
                    {team.plan ? <p className="text-[13.5px] leading-snug text-ink">{team.plan}</p> : <Pulse text="Planning" />}
                    {team.building_id && <p className="mt-1 text-[12px] text-ink-3">School: <b className="text-ink">{team.building_id}</b> (the map flies there)</p>}
                  </Row>
                  <Row n={2} who="Specialist Groks, at the same time" what="Each looked up one part in the records">
                    <div className="space-y-2">{specialists.map((l) => <Specialist key={l.key} lane={l} />)}</div>
                  </Row>
                  <Row n={3} who="Lead Grok" what="Wrote one answer from the findings">
                    <p className="text-[13px] text-ink-2">{team.briefing ? 'Shown above, with the sources in grey.' : running ? 'Waiting for the specialists…' : 'No answer written.'}</p>
                  </Row>
                  <Row n={4} who="Our code (not a model)" what="Checked every number and source against the data">
                    <p className="text-[13px] text-ink-2">{auditor?.answer ?? 'Runs when the answer is written.'}</p>
                  </Row>
                  <p className="pt-1 text-[11.5px] text-ink-3">
                    {team.mode === 'manual' ? 'Mode: manual (no model)' : `Live Grok API · ${team.model ?? ''}`} · {team.model_calls} Grok calls · {team.tool_calls} lookups · {team.id}
                  </p>
                </div>
              )}
            </div>
            {team.error && <p className="mt-3 border-2 border-bad bg-bad-bg px-3 py-2 text-sm text-bad">{team.error}</p>}
          </div>
        )}
      </div>
    </aside>
  )
}

function HowItWorks() {
  const items: [string, string][] = [
    ['Lead Grok', 'reads your question, finds the school, and decides which specialists to ask.'],
    ['Three specialist Groks', 'look things up at the same time: the building’s records, what parents asked, and the $900M plan.'],
    ['Lead Grok', 'writes one answer for staff, citing every source.'],
    ['Our code', 'checks every number and source in the answer against the data. Grok never makes up a number.'],
  ]
  return (
    <section className="mt-6 border-2 border-line bg-surface px-5 py-4">
      <p className="text-[13px] font-black uppercase tracking-[0.06em]">How it works</p>
      <ol className="mt-3 space-y-2.5">
        {items.map(([who, what], i) => (
          <li key={i} className="grid grid-cols-[28px_minmax(0,1fr)] gap-2 text-[14px] leading-snug">
            <span className="grid h-6 w-6 place-items-center bg-ink text-[12px] font-black text-white">{i + 1}</span>
            <span><b>{who}</b> {what}</span>
          </li>
        ))}
      </ol>
      <p className="mt-3 border-t border-line-soft pt-2.5 text-[12.5px] text-ink-3">Takes about 10 seconds. Nothing is changed: corrections and approvals stay with staff on the Evidence and Decision screens.</p>
    </section>
  )
}

function Row({ n, who, what, children }: { n: number; who: string; what: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[28px_minmax(0,1fr)] gap-2">
      <span className="grid h-6 w-6 place-items-center bg-ink text-[12px] font-black text-white">{n}</span>
      <div className="min-w-0">
        <p className="text-[13.5px]"><b>{who}</b> <span className="text-ink-2">· {what}</span></p>
        <div className="mt-1.5">{children}</div>
      </div>
    </div>
  )
}

function Specialist({ lane }: { lane: Lane }) {
  const [open, setOpen] = useState(false)
  const who = WHO[lane.key] ?? { name: lane.title, does: '' }
  if (lane.status === 'skipped') {
    return <p className="border border-line px-3 py-2 text-[12.5px] text-ink-3"><b>{who.name}</b>: not needed for this question.</p>
  }
  const live = lane.status === 'running' || lane.status === 'waiting'
  const showSteps = open || live
  return (
    <section className="border-2 border-ink bg-surface">
      <button type="button" onClick={() => setOpen((o) => !o)} className="flex w-full items-start gap-3 px-3.5 py-2.5 text-left">
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-2 text-[14px] font-bold">{who.name} <StatusMark s={lane.status} /></p>
          <p className="text-[12px] text-ink-3">{who.does}</p>
          {!showSteps && lane.answer && <p className="mt-1.5 line-clamp-2 text-[13px] text-ink-2">{preview(lane.answer)}</p>}
        </div>
        <span className="shrink-0 pt-0.5 text-[12px] font-bold text-ink-2">{showSteps ? 'Less' : `${lane.steps.length} lookups ›`}</span>
      </button>
      {showSteps && (
        <div className="border-t border-line-soft px-3.5 pb-3 pt-2">
          {lane.task && <p className="text-[12.5px] text-ink-2"><b className="text-ink">Asked to:</b> {lane.task}</p>}
          {lane.steps.length > 0 && (
            <ol className="mt-2 space-y-1">
              {lane.steps.map((s, i) => (
                <li key={i} className="flex items-baseline gap-2 text-[12.5px]" title={s.output_summary}>
                  <span className={s.ok ? 'text-ok' : 'text-bad'}>{s.ok ? '✓' : '✕'}</span>
                  <span className="min-w-0 flex-1 text-ink">{stepText(s)}{!s.ok && <span className="text-bad"> (failed)</span>}</span>
                  <span className="shrink-0 text-[11px] text-ink-3">{s.ms} ms</span>
                </li>
              ))}
            </ol>
          )}
          {lane.status === 'running' && <div className="mt-2"><Pulse text={lane.steps.length ? 'Reading what it found' : 'Choosing where to look'} /></div>}
          {lane.answer && <div className="mt-2 border-l-2 border-ink pl-3"><p className="text-[11px] font-bold uppercase tracking-[0.06em] text-ink-3">Finding</p><Prose text={lane.answer} small /></div>}
          {lane.grounding && <GroundingMark g={lane.grounding} />}
          {lane.error && <p className="mt-2 text-[13px] text-bad">{lane.error}</p>}
        </div>
      )}
    </section>
  )
}

function StatusMark({ s }: { s: Lane['status'] }) {
  const m = {
    waiting: ['Waiting', 'text-ink-3 border-line'], running: ['Looking', 'text-accent border-accent animate-pulse'],
    done: ['Done', 'text-ok border-ok'], skipped: ['Not needed', 'text-ink-3 border-line'], error: ['Failed', 'text-bad border-bad'],
  }[s]
  return <span className={`border px-1.5 py-px text-[10.5px] font-bold uppercase tracking-[0.05em] ${m[1]}`}>{m[0]}</span>
}

function GroundingMark({ g }: { g: Grounding }) {
  const bad = [...g.ungrounded_numbers, ...g.unknown_citations]
  return g.grounded
    ? <p className="mt-2 text-[12.5px] font-bold text-ok">✓ Checked: all {g.numbers_checked} numbers and {g.citations.length} sources match the data</p>
    : <p className="mt-2 text-[12.5px] font-bold text-bad">⚠ Could not match to the data: {bad.join(', ')}. Treat these with care.</p>
}

function Pulse({ text }: { text: string }) {
  return <p className="flex items-center gap-2 text-[13px] text-ink-3"><span className="inline-block h-2 w-2 animate-pulse bg-accent" />{text}…</p>
}

/** Minimal rendering: **bold**, line breaks, and [citation ids] as small numbered references with a sources list. */
function Prose({ text, small }: { text: string; small?: boolean }) {
  const [open, setOpen] = useState(false)
  const ids: string[] = []
  const parts = text.split(/(\*\*[^*]+\*\*|\[[a-z0-9][\w.:-]*\])/gi)
  const body = parts.map((p, i) => {
    if (p.startsWith('**')) return <b key={i} className="text-ink">{p.slice(2, -2)}</b>
    if (/^\[[a-z0-9]/i.test(p) && p.endsWith(']')) {
      const id = p.slice(1, -1)
      if (!ids.includes(id)) ids.push(id)
      return <sup key={i} title={id} className="ml-0.5 text-[10px] font-bold text-accent">{ids.indexOf(id) + 1}</sup>
    }
    return <Fragment key={i}>{p.replace(/\s+([.,;:])/g, '$1')}</Fragment>
  })
  return (
    <div>
      <p className={`whitespace-pre-line leading-snug ${small ? 'text-[13px] text-ink-2' : 'text-[14.5px]'}`}>{body}</p>
      {ids.length > 0 && (
        <div className="mt-1.5">
          <button type="button" onClick={() => setOpen((o) => !o)} className="text-[11.5px] font-bold text-ink-2 underline-offset-2 hover:underline">
            {open ? 'Hide' : 'Show'} {ids.length} source{ids.length === 1 ? '' : 's'}
          </button>
          {open && (
            <ol className="mt-1 space-y-0.5">
              {ids.map((id, n) => <li key={id} className="font-mono text-[10.5px] text-ink-3"><b className="text-accent">{n + 1}</b> {id}</li>)}
            </ol>
          )}
        </div>
      )}
    </div>
  )
}
