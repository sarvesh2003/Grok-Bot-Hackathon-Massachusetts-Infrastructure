import { useEffect, useState } from 'react'
import { ApiError, IS_MOCK, api } from './api'
import AgentTeam from './components/AgentTeam'
import { EnvelopeBar, LiveBadge, MockBadge } from './components/ui'
import { currentPlan, usePlan } from './planStore'
import DecisionReview from './screens/DecisionReview'
import EvidenceScreen from './screens/EvidenceScreen'
import ScenarioLab from './screens/ScenarioLab'

const STEPS = [
  { id: 'evidence', label: 'Evidence', Component: EvidenceScreen },
  { id: 'plan', label: 'Plan', Component: ScenarioLab },
  { id: 'decision', label: 'Decision', Component: DecisionReview },
] as const

type StepId = (typeof STEPS)[number]['id']

function readHash(): StepId {
  const h = window.location.hash.replace(/^#\/?/, '')
  return (STEPS.find((s) => s.id === h)?.id ?? 'evidence') as StepId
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
function ResetDemo() {
  const [busy, setBusy] = useState(false)
  if (IS_MOCK) return null
  const reset = async () => {
    if (!window.confirm('Reset the demo?\n\nAll reviews, plans and approvals made so far are moved to a backup, and the starting corrections come back (TechBoston proposed, Boston Latin Academy escalated).')) return
    setBusy(true)
    try {
      await api.post('/api/demo/reset', {})
      window.location.hash = '#/evidence'
      window.location.reload()
    } catch (e) {
      setBusy(false)
      window.alert(`Reset failed: ${e instanceof ApiError ? e.message : String(e)}`)
    }
  }
  return (
    <button type="button" onClick={reset} disabled={busy} title="Put the demo back to its starting state"
      className="h-8 shrink-0 whitespace-nowrap px-2 text-[13px] font-bold text-brick-ink underline-offset-4 hover:text-white hover:underline disabled:opacity-50">
      {busy ? 'Resetting…' : 'Reset demo'}
    </button>
  )
}

export default function App() {
  const [step, setStep] = useState<StepId>(readHash)
  useEffect(() => {
    const on = () => setStep(readHash())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  const Active = STEPS.find((s) => s.id === step)!.Component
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
          <nav aria-label="Workflow" className="flex items-center gap-1">
            {STEPS.map((s) => {
              const on = s.id === step
              return (
                <a
                  key={s.id}
                  href={`#/${s.id}`}
                  aria-current={on ? 'page' : undefined}
                  className={`flex h-10 items-center px-3.5 text-[15px] transition-colors ${on ? 'bg-white/[0.16] font-bold text-white' : 'text-brick-ink hover:bg-white/10 hover:text-white'}`}
                >
                  {s.label}
                </a>
              )
            })}
          </nav>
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
      {IS_MOCK && (
        <p className="border-b border-change-line bg-change-bg py-1.5 text-center text-xs text-accent">
          Mock mode shows fixtures from the repo, not live results. Remove <code className="font-semibold">?mock</code> from the address to use the backend.
        </p>
      )}

      <main className="min-h-0 w-full flex-1 overflow-y-auto">
        <Active />
      <AgentTeam open={teamOpen} onClose={() => setTeamOpen(false)} />

      <footer className="mx-auto w-full max-w-[1440px] px-6 py-4 text-xs text-ink-3">
        Hackathon exercise on public, derived and simulated records. Simulated findings are not actual conditions of real schools. Staff make every decision.
      </footer>
      </main>
    </div>
  )
}
