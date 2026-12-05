// Grok agent team drawer: a lead Grok splits the question, three specialists work in parallel through our
// tools, the lead writes the briefing, and code checks every number and citation. Read-only: no agent can
// propose, accept or approve anything.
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

const PRESETS = [
  "TechBoston's boiler is rated Good. Is that right, and what does it change in the $900M plan?",
  'Parents at Quincy Elementary keep asking about heat. What does the evidence say, and is Quincy in the plan?',
  "O'Bryant is overcrowded. Is it funded, and what would funding it displace?",
]

const ROLE: Record<string, string> = {
  evidence: 'Profiles, cited evidence, conflict check',
  community: 'Questions raised in committee minutes',
  planner: 'Options, $900M MILP plan, comparisons',
}

export default function AgentTeam({ open, onClose }: { open: boolean; onClose: () => void }) {
  const selected = useFocus().selected
  const [question, setQuestion] = useState(PRESETS[0])
  const [team, setTeam] = useState<Team | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const focused = useRef<string | null>(null)

  // Poll the live state while the team works.
  useEffect(() => {
    if (!team || team.status !== 'running') return
    const t = window.setTimeout(async () => {
      try { setTeam(await api.get<Team>(`/api/agent/orchestrations/${team.id}`)) }
      catch (e) { setError(e instanceof ApiError ? e.message : String(e)) }
    }, 700)
    return () => window.clearTimeout(t)
  }, [team])

  // The map follows the team: fly to the school the lead resolved.
  useEffect(() => {
    const id = team?.building_id
    if (id && focused.current !== `${team.id}:${id}`) { focused.current = `${team.id}:${id}`; requestFocus(id) }
  }, [team])

  const run = async () => {
    setBusy(true); setError(null); setTeam(null)
    try { setTeam(await api.post<Team>('/api/agent/orchestrate', { question, building_id: null, mode: 'auto' })) }
    catch (e) { setError(e instanceof ApiError ? e.message : String(e)) }
    finally { setBusy(false) }
  }

  const running = busy || team?.status === 'running'
  const lead = team?.lanes.find((l) => l.key === 'lead')
  const specialists = team?.lanes.filter((l) => l.kind === 'specialist') ?? []
  const auditor = team?.lanes.find((l) => l.kind === 'auditor')
  const secs = team ? Math.max(0, ((team.finished_at ? Date.parse(team.finished_at) : Date.now()) - Date.parse(team.started_at)) / 1000) : 0

  return (
    <aside
      aria-label="Grok agent team"
      aria-hidden={!open}
      className={`fixed bottom-0 right-0 top-[60px] z-[1050] flex w-[min(680px,100vw)] flex-col border-l-2 border-ink bg-canvas transition-transform duration-200 ${open ? 'translate-x-0' : 'pointer-events-none translate-x-full'}`}
    >
      <div className="flex items-start gap-4 border-b-2 border-ink bg-ink px-6 py-4 text-white">
        <div className="min-w-0 flex-1">
          <p className="text-[18px] font-black tracking-[-0.01em]">Grok agent team</p>
          <p className="mt-0.5 text-[13px] text-white/75">A lead Grok splits the question. Three specialist Groks investigate in parallel through our tools. Code checks every number. Staff decide.</p>
        </div>
        <button type="button" onClick={onClose} className="h-9 px-3 text-sm font-bold text-white/80 hover:bg-white/10 hover:text-white">Close</button>
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-5">
        <label htmlFor="team-q" className="text-[13px] font-bold">Question for the team</label>
        <textarea
          id="team-q" value={question} onChange={(e) => setQuestion(e.target.value)} rows={2}
          className="mt-1.5 w-full resize-none border-2 border-ink bg-surface px-3 py-2 text-[15px] leading-snug outline-none focus:border-accent"
        />
        <div className="mt-2 flex flex-wrap gap-1.5">
          {PRESETS.map((p) => (
            <button key={p} type="button" onClick={() => setQuestion(p)}
              className={`border px-2 py-1 text-left text-[12px] ${question === p ? 'border-accent bg-accent-50 text-accent' : 'border-line bg-surface text-ink-2 hover:border-ink'}`}>
              {p.split(/[.?]/)[0]}
            </button>
          ))}
        </div>
        <div className="mt-3 flex items-center gap-3">
          <Button variant="primary" onClick={run} disabled={running || !question.trim()}>
            {running ? 'Team working…' : 'Ask the Grok team'}
          </Button>
          {selected && <span className="text-[12px] text-ink-3">The lead picks the school from your question. Selected on the map: {selected}</span>}
        </div>
        {error && <p className="mt-3 border-2 border-bad bg-bad-bg px-3 py-2 text-sm text-bad">{error}</p>}

        {team && (
          <div className="mt-5 space-y-4">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-ink-3">
              <ModeMark mode={team.mode} />
              {team.model && <span className="font-mono">{team.model}</span>}
              <span>{secs.toFixed(1)} s</span>
              <span>{team.model_calls} Grok calls · {team.tool_calls} tool calls</span>
              <span className="font-mono">{team.id}</span>
            </div>

            <LaneCard lane={lead} label="1 · Lead Grok plans" accent>
              {team.plan ? <p className="text-[14px] leading-snug">{team.plan}</p> : <Pulse text="Reading the question and the school roster" />}
              {team.building_id && <p className="mt-1.5 text-[12px] text-ink-3">School: <b className="text-ink">{team.building_id}</b> (map flies there)</p>}
            </LaneCard>

            <div>
              <p className="mb-1.5 text-[12px] font-bold uppercase tracking-[0.06em] text-ink-3">2 · Specialists, in parallel</p>
              <div className="space-y-2.5">{specialists.map((l) => <Specialist key={l.key} lane={l} />)}</div>
            </div>

            <LaneCard lane={lead?.status === 'done' || team.briefing ? { ...lead!, status: team.briefing ? 'done' : lead!.status } : undefined} label="3 · Lead Grok briefs staff" accent>
              {team.briefing ? <Prose text={team.briefing} /> : team.status === 'running' ? <Pulse text="Waiting for the specialists" /> : <p className="text-[13px] text-ink-2">{team.note ?? team.error ?? 'No briefing.'}</p>}
              {team.grounding && <GroundingMark g={team.grounding} />}
              {team.briefing && team.note && <p className="mt-2 text-[12px] font-bold text-sim">{team.note}</p>}
              <p className="mt-2 text-[11px] text-ink-3">AI-assisted, staff-reviewed. Grok wrote the words; every number comes from a tool.</p>
            </LaneCard>

            {auditor && (
              <div className="border-2 border-line bg-surface px-4 py-3">
                <p className="flex items-center gap-2 text-[13px] font-bold">4 · Auditor <span className="font-normal text-ink-3">(code, not a model)</span> <StatusMark s={auditor.status} /></p>
                <p className="mt-1 text-[13px] text-ink-2">{auditor.answer ?? 'Checks every number and citation once the team finishes.'}</p>
              </div>
            )}
            {team.error && <p className="border-2 border-bad bg-bad-bg px-3 py-2 text-sm text-bad">{team.error}</p>}
          </div>
        )}
      </div>
    </aside>
  )
}

function LaneCard({ lane, label, accent, children }: { lane?: Lane; label: string; accent?: boolean; children: ReactNode }) {
  return (
    <section className={`border-2 bg-surface px-4 py-3 ${accent ? 'border-accent' : 'border-ink'}`}>
      <p className="mb-1.5 flex items-center gap-2 text-[12px] font-bold uppercase tracking-[0.06em] text-accent">{label} {lane && <StatusMark s={lane.status} />}</p>
      {children}
    </section>
  )
}

function Specialist({ lane }: { lane: Lane }) {
  const [open, setOpen] = useState(true)
  return (
    <section className={`border-2 bg-surface ${lane.status === 'skipped' ? 'border-line opacity-60' : 'border-ink'}`}>
      <button type="button" onClick={() => setOpen((o) => !o)} className="flex w-full items-start gap-3 px-4 py-2.5 text-left">
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-2 text-[14px] font-bold">{lane.title} <StatusMark s={lane.status} /></p>
          <p className="text-[12px] text-ink-3">{ROLE[lane.key]}</p>
        </div>
        <span className="pt-0.5 text-[12px] text-ink-3">{lane.tool_calls} tools · {lane.model_calls} Grok</span>
      </button>
      {open && lane.status !== 'skipped' && (
        <div className="border-t border-line-soft px-4 pb-3 pt-2">
          {lane.task && <p className="text-[13px] text-ink-2"><b className="text-ink">Task:</b> {lane.task}</p>}
          {lane.steps.length > 0 && (
            <ol className="mt-2 space-y-1">
              {lane.steps.map((s, i) => (
                <li key={i} className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-baseline gap-2 font-mono text-[11.5px]">
                  <span className={s.ok ? 'text-ok' : 'text-bad'}>{s.ok ? '→' : '✕'}</span>
                  <span className="truncate" title={s.output_summary}><b className="text-ink">{s.tool}</b> <span className="text-ink-2">{argText(s.input)}</span> <span className="text-ink-3">{s.output_summary}</span></span>
                  <span className="text-ink-3">{s.ms} ms</span>
                </li>
              ))}
            </ol>
          )}
          {lane.status === 'running' && <div className="mt-2"><Pulse text={lane.steps.length ? 'Reading results' : 'Choosing tools'} /></div>}
          {lane.answer && <div className="mt-2 border-l-2 border-ink pl-3"><Prose text={lane.answer} small /></div>}
          {lane.grounding && <GroundingMark g={lane.grounding} />}
          {lane.error && <p className="mt-2 text-[13px] text-bad">{lane.error}</p>}
        </div>
      )}
      {lane.status === 'skipped' && <p className="px-4 pb-2.5 text-[12px] text-ink-3">The lead did not need this specialist for this question.</p>}
    </section>
  )
}

const argText = (input: Record<string, unknown>) =>
  Object.entries(input).filter(([, v]) => typeof v === 'string' || typeof v === 'number').map(([, v]) => String(v)).join(' ')

function StatusMark({ s }: { s: Lane['status'] }) {
  const m = {
    waiting: ['Waiting', 'text-ink-3 border-line'], running: ['Working', 'text-accent border-accent animate-pulse'],
    done: ['Done', 'text-ok border-ok'], skipped: ['Not needed', 'text-ink-3 border-line'], error: ['Failed', 'text-bad border-bad'],
  }[s]
  return <span className={`border px-1.5 py-px text-[10.5px] font-bold uppercase tracking-[0.05em] ${m[1]}`}>{m[0]}</span>
}

function ModeMark({ mode }: { mode: Team['mode'] }) {
  return mode === 'manual'
    ? <span className="border border-ink-3 px-1.5 py-px font-bold text-ink-2">Mode: manual (no model)</span>
    : <span className="border border-ok bg-ok-bg px-1.5 py-px font-bold text-ok">Mode: live Grok API</span>
}

function GroundingMark({ g }: { g: Grounding }) {
  const bad = [...g.ungrounded_numbers, ...g.unknown_citations]
  return g.grounded
    ? <p className="mt-2 text-[12px] font-bold text-ok">✓ {g.numbers_checked} numbers and {g.citations.length} citations traced to tool output</p>
    : <p className="mt-2 text-[12px] font-bold text-bad">✕ Not traced to tool output: {bad.join(', ')}</p>
}

function Pulse({ text }: { text: string }) {
  return <p className="flex items-center gap-2 text-[13px] text-ink-3"><span className="inline-block h-2 w-2 animate-pulse bg-accent" />{text}…</p>
}

/** Minimal rendering: **bold**, [citation ids] as small chips, line breaks. */
function Prose({ text, small }: { text: string; small?: boolean }) {
  const parts = text.split(/(\*\*[^*]+\*\*|\[[a-z0-9][\w.:-]*\])/gi)
  return (
    <p className={`whitespace-pre-line leading-snug ${small ? 'text-[13px] text-ink-2' : 'text-[14.5px]'}`}>
      {parts.map((p, i) => p.startsWith('**') ? <b key={i} className="text-ink">{p.slice(2, -2)}</b>
        : /^\[[a-z0-9]/i.test(p) && p.endsWith(']') ? <span key={i} className="mx-0.5 bg-canvas px-1 font-mono text-[10.5px] text-ink-3">{p.slice(1, -1)}</span>
          : <Fragment key={i}>{p}</Fragment>)}
    </p>
  )
}
