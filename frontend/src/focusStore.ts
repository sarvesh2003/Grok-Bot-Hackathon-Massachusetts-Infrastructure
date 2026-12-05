// Which building is selected on the Evidence screen, and requests from the Grok agent team to fly there.
import { useSyncExternalStore } from 'react'

interface FocusState {
  selected: string | null              // written by the Evidence screen
  request: { id: string; n: number } | null   // written by the agent panel; n makes repeats distinct
}

let state: FocusState = { selected: null, request: null }
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())

export function setSelectedBuilding(id: string | null) {
  if (state.selected === id) return
  state = { ...state, selected: id }
  emit()
}

export function requestFocus(id: string) {
  state = { ...state, request: { id, n: (state.request?.n ?? 0) + 1 } }
  emit()
}

export function useFocus(): FocusState {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l) },
    () => state,
  )
}
