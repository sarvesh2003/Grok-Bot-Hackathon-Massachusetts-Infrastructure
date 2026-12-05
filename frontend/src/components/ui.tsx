// Shared UI primitives (P4-A owns; P4-B reuses).
import type { ReactNode } from 'react'
import type { ApiError } from '../api'
import type { Label } from '../types'

const LABEL_STYLE: Record<Label, string> = {
  PUBLIC: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  DERIVED: 'bg-sky-50 text-sky-800 ring-sky-200',
  SIMULATED: 'bg-violet-50 text-violet-800 ring-violet-200',
}

/** Provenance badge. Every number on screen carries one. */
export function LabelBadge({ label }: { label: Label }) {
  return (
    <span
      title={label === 'SIMULATED' ? 'Synthetic stand-in for owner-internal data; not a real condition' : label === 'PUBLIC' ? 'Real published data' : 'Computed from labeled inputs'}
      className={`inline-flex items-center rounded px-1.5 py-px text-[10px] font-semibold tracking-wide ring-1 ring-inset ${LABEL_STYLE[label]}`}
    >
      {label}
    </span>
  )
}

export function MockBadge() {
  return (
    <span
      title="Showing fixtures from the repo, not live backend results"
      className="rounded-md bg-amber-400 px-2 py-0.5 text-xs font-bold tracking-wider text-amber-950 shadow-sm"
    >
      MOCK DATA
    </span>
  )
}

export function Card({ title, right, children, className = '' }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-xl border border-stone-200 bg-white shadow-sm ${className}`}>
      {(title || right) && (
        <header className="flex items-center justify-between gap-3 border-b border-stone-100 px-4 py-2.5">
          <h2 className="text-[13px] font-semibold uppercase tracking-wide text-stone-500">{title}</h2>
          {right}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  )
}

export function Loading({ what = 'Loading' }: { what?: string }) {
  return <p className="animate-pulse text-sm text-stone-400">{what}…</p>
}

/** A failed live call is shown as a failure. Never replaced by fixtures. */
export function ErrorBox({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  return (
    <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
      <p className="font-semibold">Couldn't load {error.path}</p>
      <p className="mt-0.5">{error.message}</p>
      {onRetry && (
        <button onClick={onRetry} className="mt-1.5 text-xs font-semibold underline underline-offset-2">
          Retry
        </button>
      )}
    </div>
  )
}

export function Unavailable({ children = 'Not available' }: { children?: ReactNode }) {
  return <span className="italic text-stone-400">{children}</span>
}

export const usd = (n: number | null | undefined, digits = 2) => {
  if (n === null || n === undefined) return null
  const a = Math.abs(n)
  const s = a >= 1e9 ? `$${(a / 1e9).toFixed(digits)}B` : a >= 1e6 ? `$${(a / 1e6).toFixed(digits)}M` : a >= 1e3 ? `$${Math.round(a / 1e3)}K` : `$${a.toFixed(0)}`
  return n < 0 ? `−${s}` : s
}

export const pct = (n: number | null | undefined) => (n === null || n === undefined ? null : `${Math.round(n * 100)}%`)

const COND_STYLE: Record<number, string> = {
  1: 'bg-emerald-100 text-emerald-900',
  2: 'bg-emerald-50 text-emerald-800',
  3: 'bg-amber-50 text-amber-800',
  4: 'bg-orange-100 text-orange-900',
  5: 'bg-red-600 text-white',
}
const COND_TEXT = ['', 'Excellent', 'Good', 'Fair', 'Poor', 'Critical']

export function ConditionChip({ value }: { value: number | null }) {
  if (!value) return <Unavailable>—</Unavailable>
  return (
    <span className={`inline-flex min-w-[78px] items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium ${COND_STYLE[value]}`}>
      <b className="tabular-nums">{value}</b> {COND_TEXT[value]}
    </span>
  )
}
