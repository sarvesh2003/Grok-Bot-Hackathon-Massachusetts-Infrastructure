import { useEffect, useState } from 'react'
import { ApiError, IS_MOCK, api } from './api'
import AgentTeam from './components/AgentTeam'
import FloatingNav from './components/FloatingNav'
import { ConfirmModal, Modal } from './components/Modal'
import Pipeline from './components/Pipeline'
import ReviewTray from './components/ReviewTray'
import { EnvelopeBar, LiveBadge, MockBadge } from './components/ui'
import { currentPlan, usePlan } from './planStore'
import DecisionReview from './screens/DecisionReview'
import EvidenceScreen from './screens/EvidenceScreen'
import ReviewScreen from './screens/ReviewScreen'
import ScenarioLab from './screens/ScenarioLab'
import { STEP_ORDER, type StepId } from './steps'

function readHash(): StepId {
  const h = window.location.hash.replace(/^#\/?/, '')
  return STEP_ORDER.find((s) => s === h) ?? 'evidence'
}

function Logo() {
  return (
    <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden className="shrink-0">
      <rect x="1" y="1" width="20" height="20" fill="white" />
      <path d="M6 15.5V10l5-3.5 5 3.5v5.5" fill="none" stroke="var(--color-accent)" strokeWidth="1.8" strokeLinejoin="miter" />
      <path d="M11 9.5v5M8.5 12h5" stroke="var(--color-ink)" strokeWidth="1.8" />
    </svg>
  )
}

// Hosted demo only: put the starting corrections back (the server keeps a backup), then reload to clear page state.
// In-page dialogs only (no browser pop-ups).
function ResetDemo() {
  const [busy, setBusy] = useState(false)
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState<string | null>(null)
  if (IS_MOCK) return null
  const reset = async () => {
    setBusy(true)
    try {
      await api.post('/api/demo/reset', {})
      window.location.hash = '#/evidence'
      window.location.reload()
    } catch (e) {
      setBusy(false)
      setError(`Reset failed: ${e instanceof ApiError ? e.message : String(e)}`)
    }
  }
  return (
    <>
      <button type="button" onClick={() => setAsking(true)} disabled={busy} title="Put the demo back to its starting state"
        className="h-8 shrink-0 whitespace-nowrap px-2 text-[13px] font-bold text-brick-ink underline-offset-4 hover:text-white hover:underline disabled:opacity-50">
        {busy ? 'Resetting…' : 'Reset demo'}
      </button>
      {asking && (
        <ConfirmModal
          title="Reset the demo?"
          text="All reviews, plans and approvals made so far are moved to a backup, and the starting corrections come back (TechBoston proposed, Boston Latin Academy escalated)."
          okLabel="Reset demo"
          onOk={() => { void reset() }}
          onClose={() => setAsking(false)}
        />
      )}
      {error && (
        <Modal title="Reset failed" onClose={() => setError(null)}>
          <p className="text-[15px] text-ink-2">{error}</p>
        </Modal>
      )}
    </>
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
  const [teamOpen, setTeamOpen] = useState(false)

  return (
    <div className="flex h-screen flex-col overflow-hidden">
      <header className="relative z-[1100] shrink-0 bg-accent text-white">
        <div className="mx-auto flex h-[60px] max-w-[1440px] items-center gap-7 px-8">
          <a href="#/evidence" className="flex items-center gap-2.5 text-white">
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
            <ResetDemo />
          </div>
        </div>
      </header>
      <Pipeline step={step} />
      {IS_MOCK && (
        <p className="border-b border-change-line bg-change-bg py-1.5 text-center text-xs text-accent">
          Mock mode shows fixtures from the repo, not live results. Remove <code className="font-semibold">?mock</code> from the address to use the backend.
        </p>
      )}

      <main className={`min-h-0 w-full flex-1 ${step === 'evidence' ? 'overflow-hidden' : 'overflow-y-auto'}`}>
        {step === 'evidence' && <EvidenceScreen />}
        {step === 'review' && <ReviewScreen />}
        {step === 'plan' && <ScenarioLab />}
        {step === 'decision' && <DecisionReview />}
      <AgentTeam open={teamOpen} onClose={() => setTeamOpen(false)} />

      {step !== 'evidence' && (
        <footer className="mx-auto w-full max-w-[1440px] px-6 py-4 pb-24 text-xs text-ink-3">
          Hackathon exercise on public, derived and simulated records. Simulated findings are not actual conditions of real schools. Staff make every decision.
        </footer>
      )}
      </main>

      <ReviewTray step={step} />
      <FloatingNav step={step} />
    </div>
  )
}
