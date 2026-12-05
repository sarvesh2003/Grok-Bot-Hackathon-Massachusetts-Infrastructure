// The plan currently on screen, shared by Plan, Decision and the top-bar envelope (P4-B).
// Holds only backend results; computes nothing.
import { useSyncExternalStore } from 'react'
import type { PortfolioResult, ScenarioComparison } from './types'

export interface PlanState {
  raw: PortfolioResult | null          // plan on original records
  corrected: PortfolioResult | null    // plan on the snapshot with accepted corrections
  comparison: ScenarioComparison | null
  correctedSnapshotId: string | null
}

let state: PlanState = { raw: null, corrected: null, comparison: null, correctedSnapshotId: null }
const listeners = new Set<() => void>()

export function setPlan(patch: Partial<PlanState>) {
  state = { ...state, ...patch }
  listeners.forEach((l) => l())
}

export function usePlan(): PlanState {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l) },
    () => state,
  )
}

/** The plan staff are looking at: corrected when it exists, else raw. */
export const currentPlan = (s: PlanState) => s.corrected ?? s.raw
