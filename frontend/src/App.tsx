import { useEffect, useState, type ReactNode } from 'react'
import { ApiError, IS_MOCK, api } from './api'
import AgentTeam from './components/AgentTeam'
import { ConfirmModal } from './components/Modal'
import { EnvelopeBar, LiveBadge, MockBadge } from './components/ui'
import { requestFocus } from './focusStore'
import { currentPlan, setPlan, usePlan } from './planStore'
import { removeFromReview, resetReview, setConfirmed, useReview } from './reviewStore'
import DecisionReview from './screens/DecisionReview'
import EvidenceScreen from './screens/EvidenceScreen'
import ReviewScreen from './screens/ReviewScreen'
import ScenarioLab from './screens/ScenarioLab'

const STEPS = [
  { id: 'evidence', label: 'Evidence' },
  { id: 'review', label: 'Review' },
  { id: 'plan', label: 'Plan' },
  { id: 'decision', label: 'Decision' },
] as const

type StepId = (typeof STEPS)[number]['id']

function readHash(): StepId {
  const h = window.location.hash.replace(/^#\/?/, '')
  return (STEPS.find((s) => s.id === h)?.id ?? 'evidence') as StepId
}
const go = (id: StepId) => { window.location.hash = `#/${id}` }
const clearPlan = () => setPlan({ raw: null, corrected: null, comparison: null, correctedSnapshotId: null })
const usdM = (n: number) => `$${(n / 1e6).toFixed(1)}M`

function Logo() {
  return (
    <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden className="shrink-0">
      <rect x="1" y="1" width="20" height="20" fill="white" />
      <path d="M6 15.5V10l5-3.5 5 3.5v5.5" fill="none" stroke="var(--color-accent)" strokeWidth="1.8" strokeLinejoin="miter" />
      <path d="M11 9.5v5M8.5 12h5" stroke="var(--color-ink)" strokeWidth="1.8" />
    </svg>
  )
}

export default function App() {
  const [step, setStep] = useState<StepId>(readHash)
  useEffect(() => {
    const on = () => setStep(readHash())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  const plan = currentPlan(usePlan())
  const review = useReview()
  const [teamOpen, setTeamOpen] = useState(false)
  const [restart, setRestart] = useState<null | 'evidence' | 'review'>(null)
  const [busy, setBusy] = useState(false)
  const [reviewError, setReviewError] = useState<string | null>(null)

  const items = review.order.map((id) => review.items[id]).filter(Boolean)
  const n = items.length
  const pending = items.filter((it) => !it.decision || it.comment.trim().length < 2).length
  const canConfirm = !review.confirmed && n > 0 && review.reviewer.trim().length > 1 && pending === 0 && !busy
  const idx = STEPS.findIndex((s) => s.id === step)

  const done: Record<StepId, boolean> = { evidence: n > 0 && idx > 0, review: review.confirmed, plan: !!plan && idx > 2, decision: false }
  const reachable: Record<StepId, boolean> = { evidence: true, review: n > 0 || review.confirmed, plan: review.confirmed, decision: review.confirmed && !!plan }
  const status: Record<StepId, string> = {
    evidence: n ? `${n} selected` : 'none selected',
    review: review.confirmed ? 'confirmed' : n ? `${pending} to decide` : 'not started',
    plan: plan ? `${usdM(plan.spend_usd)} · ${new Set(plan.selected.map((s) => s.building_id)).size} schools` : 'not run',
    decision: plan && review.confirmed ? 'ready' : 'not run',
  }

  function navigate(id: StepId) {
    if (review.confirmed && (id === 'evidence' || (id === 'review' && idx > 1))) { setRestart(id); return }
    go(id)
  }

  async function confirm() {
    if (!canConfirm) return
    setBusy(true); setReviewError(null)
    // Team rule: no bulk approve. One call per correction, each with its own decision and comment; stop at the first error.
    for (const it of items) {
      try {
        await api.reviewOverride(it.o.id, { status: it.decision!, reviewer: review.reviewer.trim(), review_reason: it.comment.trim() })
      } catch (e) {
        const msg = e instanceof ApiError ? e.message : String(e)
        setReviewError(`Could not save the decision for ${it.name} (${it.o.system}): ${msg}. Later items were not sent.`)
        setBusy(false)
        return
      }
    }
    setBusy(false)
    setConfirmed(true)
    go('plan')
  }

  return (
    <div className="flex h-screen flex-col overflow-hidden">
      <header className="relative z-[1100] shrink-0 bg-accent text-white">
        <div className="mx-auto flex h-[60px] max-w-[1440px] items-center gap-7 px-8">
          <a href="#/evidence" onClick={(e) => { e.preventDefault(); navigate('evidence') }} className="flex items-center gap-2.5 text-white">
            <Logo />
            <span className="text-[19px] font-black tracking-[-0.01em]">SchoolImpact+</span>
          </a>
          <div className="ml-auto flex items-center gap-6">
            <button
              type="button" onClick={() => setTeamOpen((o) => !o)} aria-expanded={teamOpen}
              className={`flex h-10 shrink-0 items-center gap-2 whitespace-nowrap border-2 px-3.5 text-[14px] font-bold transition-colors ${teamOpen ? 'border-white bg-white text-accent' : 'border-white/70 text-white hover:border-white hover:bg-white/10'}`}
            >
              <span aria-hidden className="grid grid-cols-2 gap-[2px]"><i className="h-[5px] w-[5px] bg-current" /><i className="h-[5px] w-[5px] bg-current" /><i className="h-[5px] w-[5px] bg-current" /><i className="h-[5px] w-[5px] bg-current" /></span>
              Ask Grok agents
            </button>
            <EnvelopeBar planned={plan?.spend_usd ?? null} limit={plan?.request.budget_usd} />
            {IS_MOCK ? <MockBadge /> : <LiveBadge />}
          </div>
        </div>
      </header>
      <nav aria-label="Workflow" className="relative z-[1050] shrink-0 border-b-2 border-ink bg-surface">
        <ol className="mx-auto flex h-16 max-w-[1440px] items-center px-8">
          {STEPS.map((s, i) => {
            const cur = s.id === step
            const ok = done[s.id] && !cur
            const enabled = reachable[s.id] || cur
            return (
              <li key={s.id} className={`flex items-center ${i < STEPS.length - 1 ? 'flex-1' : ''}`}>
                <button type="button" disabled={!enabled} onClick={() => navigate(s.id)} aria-current={cur ? 'step' : undefined}
                  className="flex items-center gap-2.5 text-left disabled:cursor-not-allowed disabled:opacity-50">
                  <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-full text-sm font-black ${cur ? 'bg-accent text-white' : ok ? 'bg-ok text-white' : 'border-2 border-line bg-canvas text-ink-3'}`}>{ok ? '✓' : i + 1}</span>
                  <span>
                    <span className={`block text-[15px] font-bold leading-tight ${cur ? 'text-accent' : ''}`}>{s.label}</span>
                    <span className="block text-xs text-ink-3">{status[s.id]}</span>
                  </span>
                </button>
                {i < STEPS.length - 1 && <span aria-hidden className={`mx-4 h-[3px] flex-1 ${ok ? 'bg-ok' : 'bg-line'}`} />}
              </li>
            )
          })}
        </ol>
      </nav>
      {IS_MOCK && (
        <p className="border-b border-change-line bg-change-bg py-1.5 text-center text-xs text-accent">
          Mock mode shows fixtures from the repo, not live results. Remove <code className="font-semibold">?mock</code> from the address to use the backend.
        </p>
      )}

      <main className="min-h-0 w-full flex-1 overflow-y-auto">
        {step === 'evidence' && <EvidenceScreen />}
        {step === 'review' && <ReviewScreen error={reviewError} />}
        {step === 'plan' && <ScenarioLab />}
        {step === 'decision' && <DecisionReview />}
      <AgentTeam open={teamOpen} onClose={() => setTeamOpen(false)} />

      <footer className="mx-auto w-full max-w-[1440px] px-6 py-4 pb-24 text-xs text-ink-3">
        Hackathon exercise on public, derived and simulated records. Simulated findings are not actual conditions of real schools. Staff make every decision.
      </footer>
      </main>

      {step === 'evidence' && <Tray onGo={() => go('review')} />}

      <div className="fixed bottom-4 right-4 z-[1500] flex items-center gap-3 border-2 border-ink bg-surface px-3 py-2">
        {step === 'evidence' && <>
          <span className="text-xs text-ink-3">{n ? `${n} in review` : 'Add schools to review'}</span>
          <NavBtn primary disabled={n === 0} onClick={() => go('review')}>Next: review →</NavBtn>
        </>}
        {step === 'review' && <>
          <NavBtn onClick={() => navigate('evidence')}>← Evidence</NavBtn>
          <span className="text-xs text-ink-3">{review.confirmed ? 'Confirmed' : !review.reviewer ? 'Add a reviewer' : pending ? `${pending} need a decision and comment` : 'Ready'}</span>
          {review.confirmed
            ? <NavBtn primary onClick={() => go('plan')}>Next: plan →</NavBtn>
            : <NavBtn primary disabled={!canConfirm} onClick={confirm}>{busy ? 'Saving…' : 'Confirm'}</NavBtn>}
        </>}
        {step === 'plan' && <>
          <NavBtn onClick={() => navigate('review')}>← Review</NavBtn>
          <span className="text-xs text-ink-3">{plan ? 'Plan ready' : 'Run a plan first'}</span>
          <NavBtn primary disabled={!plan} onClick={() => go('decision')}>Next: decision →</NavBtn>
        </>}
        {step === 'decision' && <>
          <NavBtn onClick={() => go('plan')}>← Plan</NavBtn>
          <span className="text-xs text-ink-3">Staff make the final decision</span>
        </>}
      </div>

      {restart === 'evidence' && (
        <ConfirmModal title="Start over?" text="Start over from Evidence? Your selections, review decisions and the plan will be cleared."
          okLabel="Clear and start over" onOk={() => { resetReview(); clearPlan(); setReviewError(null); go('evidence') }} onClose={() => setRestart(null)} />
      )}
      {restart === 'review' && (
        <ConfirmModal title="Back to Review?" text="These decisions are already saved. The review is shown read-only; the plan stays as it is."
          okLabel="Go to Review" onOk={() => go('review')} onClose={() => setRestart(null)} />
      )}
    </div>
  )
}

function NavBtn({ children, primary, disabled, onClick }: { children: ReactNode; primary?: boolean; disabled?: boolean; onClick: () => void }) {
  return (
    <button type="button" disabled={disabled} onClick={onClick}
      className={`h-10 px-4 text-sm font-bold disabled:cursor-not-allowed disabled:opacity-45 ${primary ? 'bg-accent text-white hover:bg-accent-hover' : 'border-2 border-ink bg-surface hover:bg-canvas'}`}>{children}</button>
  )
}

/** Floating "In review (n)" tray, bottom-left on Evidence. */
function Tray({ onGo }: { onGo: () => void }) {
  const r = useReview()
  const [open, setOpen] = useState(false)
  const items = r.order.map((id) => r.items[id]).filter(Boolean)
  return (
    <div className="fixed bottom-4 left-4 z-[1500]">
      {open && (
        <div role="dialog" aria-label="In review" className="absolute bottom-[52px] left-0 w-[340px] border-2 border-ink bg-surface">
          <p className="border-b-2 border-ink px-4 py-2.5 text-sm font-black">In review · {items.length}</p>
          {items.length === 0 ? <p className="px-4 py-3 text-sm text-ink-2">Nothing added yet.</p> : (
            <ul className="max-h-[40vh] divide-y divide-line overflow-y-auto">
              {items.map((it) => (
                <li key={it.o.id} className="flex items-center gap-2 px-4 py-2">
                  <button type="button" onClick={() => requestFocus(it.o.building_id)} className="min-w-0 flex-1 text-left">
                    <span className="block truncate text-sm font-bold">{it.name}</span>
                    <span className="block truncate text-xs text-ink-3">{it.o.system}</span>
                  </button>
                  <button type="button" aria-label={`Remove ${it.name}, ${it.o.system}`} onClick={() => removeFromReview([it.o.id])} className="px-1 text-lg font-bold text-ink-2 hover:text-accent">×</button>
                </li>
              ))}
            </ul>
          )}
          <div className="border-t-2 border-ink p-2"><button type="button" disabled={!items.length} onClick={onGo} className="h-10 w-full bg-accent text-sm font-bold text-white disabled:opacity-45">Go to review →</button></div>
        </div>
      )}
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}
        className="flex h-11 items-center gap-2 border-2 border-ink bg-surface px-3.5 text-sm font-bold hover:bg-canvas">
        <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden fill="none" stroke="currentColor" strokeWidth="2"><path d="M6 4h10M6 9h10M6 14h10" /><path d="M2 4h1M2 9h1M2 14h1" /></svg>
        In review
        <span className={`grid h-6 min-w-6 place-items-center px-1.5 text-xs text-white ${items.length ? 'bg-accent' : 'bg-ink-3'}`}>{items.length}</span>
      </button>
    </div>
  )
}
