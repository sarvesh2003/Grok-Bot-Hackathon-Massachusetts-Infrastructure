import { useEffect, useState } from 'react'
import { IS_MOCK } from './api'
import { MockBadge } from './components/ui'
import DecisionReview from './screens/DecisionReview'
import EvidenceScreen from './screens/EvidenceScreen'
import ScenarioLab from './screens/ScenarioLab'

const SCREENS = [
  { id: 'evidence', step: 1, title: 'Evidence & Questions', hint: 'Investigate and verify', Component: EvidenceScreen },
  { id: 'plan', step: 2, title: 'Capital Planning & Scenario Lab', hint: 'Optimize and challenge', Component: ScenarioLab },
  { id: 'decision', step: 3, title: 'Decision Review', hint: 'Defend and approve', Component: DecisionReview },
] as const

type ScreenId = (typeof SCREENS)[number]['id']

function readHash(): ScreenId {
  const h = window.location.hash.replace(/^#\/?/, '')
  return (SCREENS.find((s) => s.id === h)?.id ?? 'evidence') as ScreenId
}

export default function App() {
  const [screen, setScreen] = useState<ScreenId>(readHash)
  useEffect(() => {
    const on = () => setScreen(readHash())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  const Active = SCREENS.find((s) => s.id === screen)!.Component

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 border-b border-stone-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-[1400px] items-center gap-6 px-6 py-3">
          <div className="shrink-0">
            <p className="text-lg font-bold tracking-tight text-stone-900">
              SchoolImpact<span className="text-teal-700">+</span>
            </p>
            <p className="text-[11px] font-medium uppercase tracking-[0.14em] text-stone-400">Investigate · Verify · Optimize · Defend</p>
          </div>
          <nav className="flex flex-1 gap-1" aria-label="Screens">
            {SCREENS.map((s) => {
              const on = s.id === screen
              return (
                <a
                  key={s.id}
                  href={`#/${s.id}`}
                  aria-current={on ? 'page' : undefined}
                  className={`group flex items-center gap-2.5 rounded-lg px-3 py-2 transition-colors ${on ? 'bg-teal-50 text-teal-900' : 'text-stone-500 hover:bg-stone-100 hover:text-stone-800'}`}
                >
                  <span className={`grid h-6 w-6 place-items-center rounded-full text-xs font-bold ${on ? 'bg-teal-700 text-white' : 'bg-stone-200 text-stone-600'}`}>{s.step}</span>
                  <span className="leading-tight">
                    <span className="block text-sm font-semibold">{s.title}</span>
                    <span className="block text-[11px] opacity-70">{s.hint}</span>
                  </span>
                </a>
              )
            })}
          </nav>
          <div className="flex shrink-0 items-center gap-3">
            {IS_MOCK ? <MockBadge /> : <span className="text-xs font-medium text-emerald-700">● Live backend</span>}
          </div>
        </div>
        {IS_MOCK && (
          <p className="border-t border-amber-200 bg-amber-50 px-6 py-1 text-center text-xs text-amber-900">
            Mock mode: showing fixtures from the repo, not live results. Remove <code>?mock</code> to use the backend.
          </p>
        )}
      </header>
      <main className="mx-auto max-w-[1400px] px-6 py-6">
        <Active />
      </main>
      <footer className="mx-auto max-w-[1400px] px-6 pb-6 text-xs text-stone-400">
        Hackathon exercise on public, derived and simulated records. Simulated findings are not actual conditions of real schools. Staff make every decision.
      </footer>
    </div>
  )
}
