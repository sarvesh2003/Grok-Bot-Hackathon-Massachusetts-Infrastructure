// The review list: corrections staff added from Evidence, each with its own decision and comment (no bulk approve).
import { useSyncExternalStore } from 'react'
import type { OverrideProposal, ReviewRequest } from './types'

export type Decision = ReviewRequest['status']

export interface ReviewItem {
  o: OverrideProposal
  name: string
  decision: Decision | null
  comment: string
}

export interface ReviewState {
  items: Record<string, ReviewItem>
  order: string[]
  reviewer: string
  confirmed: boolean
}

const initial = (): ReviewState => ({ items: {}, order: [], reviewer: '', confirmed: false })
let state: ReviewState = initial()
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())
const set = (next: ReviewState) => { state = next; emit() }

export function addToReview(list: { o: OverrideProposal; name: string }[]) {
  const items = { ...state.items }
  const order = [...state.order]
  for (const { o, name } of list) {
    if (items[o.id]) continue
    items[o.id] = { o, name, decision: null, comment: '' }
    order.push(o.id)
  }
  set({ ...state, items, order })
}

export function removeFromReview(ids: string[]) {
  const items = { ...state.items }
  ids.forEach((id) => delete items[id])
  set({ ...state, items, order: state.order.filter((id) => !ids.includes(id)) })
}

export function setDecision(id: string, decision: Decision) {
  const it = state.items[id]; if (!it) return
  set({ ...state, items: { ...state.items, [id]: { ...it, decision } } })
}

export function setComment(id: string, comment: string) {
  const it = state.items[id]; if (!it) return
  set({ ...state, items: { ...state.items, [id]: { ...it, comment } } })
}

export function setReviewer(reviewer: string) { set({ ...state, reviewer }) }
export function setConfirmed(confirmed: boolean) { set({ ...state, confirmed }) }
export function resetReview() { set(initial()) }

export function useReview(): ReviewState {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l) },
    () => state,
  )
}
