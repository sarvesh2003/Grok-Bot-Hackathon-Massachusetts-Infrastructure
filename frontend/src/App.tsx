import { useEffect, useState } from 'react'
import { IS_MOCK } from './api'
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
      <rect x="1" y="1" width="20" height="20" rx="6" fill="var(--color-ink)" />
      <path d="M6 15.5V10l5-3.5 5 3.5v5.5" fill="none" stroke="white" strokeWidth="1.6" strokeLinejoin="round" />
      <path d="M11 9.5v5M8.5 12h5" stroke="var(--color-change-line)" strokeWidth="1.6" strokeLinecap="round" />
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
  const Active = STEPS.find((s) => s.id === step)!.Component
  const plan = currentPlan(usePlan())

  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-30 border-b border-line bg-surface/90 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-[1440px] items-center gap-6 px-6">
          <a href="#/evidence" className="flex items-center gap-2.5">
            <Logo />
            <span className="text-[15px] font-semibold tracking-[-0.01em]">SchoolImpact+</span>
            <span className="hidden rounded-md bg-line-soft px-1.5 py-0.5 text-xs font-medium text-ink-2 lg:inline">BPS · FY2028–32</span>
          </a>
          <nav aria-label="Workflow" className="flex items-center gap-1">
            {STEPS.map((s, i) => {
              const on = s.id === step
              return (
                <a
                  key={s.id}
                  href={`#/${s.id}`}
                  aria-current={on ? 'page' : undefined}
                  className={`flex h-8 items-center gap-2 rounded-lg px-3 text-sm font-medium transition-colors ${on ? 'bg-line-soft text-ink' : 'text-ink-2 hover:bg-line-soft/70 hover:text-ink'}`}
                >
                  <span className={`grid h-5 w-5 place-items-center rounded-full text-[11px] font-semibold ${on ? 'bg-ink text-white' : 'border border-line text-ink-3'}`}>{i + 1}</span>
                  {s.label}
                </a>
              )
            })}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <EnvelopeBar planned={plan?.spend_usd ?? null} limit={plan?.request.budget_usd} />
            {IS_MOCK ? <MockBadge /> : <LiveBadge />}
          </div>
        </div>
      </header>
      {IS_MOCK && (
        <p className="border-b border-change-line/60 bg-change-bg py-1.5 text-center text-xs text-change">
          Mock mode shows fixtures from the repo, not live results. Remove <code className="font-semibold">?mock</code> from the address to use the backend.
        </p>
      )}

      <main className="mx-auto w-full max-w-[1440px] flex-1">
        <Active />
      </main>

      <footer className="mx-auto w-full max-w-[1440px] px-6 py-4 text-xs text-ink-3">
        Hackathon exercise on public, derived and simulated records. Simulated findings are not actual conditions of real schools. Staff make every decision.
      </footer>
    </div>
  )
}
