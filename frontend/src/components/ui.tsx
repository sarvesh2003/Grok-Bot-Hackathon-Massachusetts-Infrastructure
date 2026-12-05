// Shared UI (P4-A owns; P4-B reuses). Modern product world: quiet surfaces, one accent, amber = change.
// State is always carried by words as well as color.
import type { ReactNode } from 'react'
import type { ApiError } from '../api'
import type { Label, ReviewStatus } from '../types'

// --- Provenance -------------------------------------------------------------------

const LABEL_STYLE: Record<Label, string> = {
  PUBLIC: 'bg-ok-bg text-ok',
  DERIVED: 'bg-accent-50 text-accent',
  SIMULATED: 'bg-sim-bg text-sim',
}
const LABEL_TEXT: Record<Label, string> = { PUBLIC: 'Public', DERIVED: 'Derived', SIMULATED: 'Simulated' }
const LABEL_TITLE: Record<Label, string> = {
  PUBLIC: 'Real published data',
  DERIVED: 'Computed from labeled inputs',
  SIMULATED: 'Synthetic stand-in for owner-internal data; not a real condition',
}

/** Provenance badge. Every number on screen carries one. */
export function LabelBadge({ label }: { label: Label }) {
  return (
    <span title={LABEL_TITLE[label]} className={`inline-flex items-center rounded-full px-1.5 py-px text-[11px] font-medium leading-4 ${LABEL_STYLE[label]}`}>
      {LABEL_TEXT[label]}
    </span>
  )
}

export function MockBadge() {
  return (
    <span title="Showing fixtures from the repo, not live backend results" className="inline-flex items-center gap-1.5 rounded-full border border-change-line bg-change-bg px-2.5 py-1 text-xs font-semibold text-change">
      <span className="h-1.5 w-1.5 rounded-full bg-change" aria-hidden /> Mock data
    </span>
  )
}

export function LiveBadge() {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 py-1 text-xs font-medium text-ink-2">
      <span className="h-1.5 w-1.5 rounded-full bg-ok" aria-hidden /> Live
    </span>
  )
}

// --- Surfaces --------------------------------------------------------------------

export function Card({ title, right, children, className = '', raised = false }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; raised?: boolean }) {
  return (
    <section className={`rounded-xl border border-line bg-surface ${raised ? 'shadow-raised' : 'shadow-card'} ${className}`}>
      {(title || right) && (
        <header className="flex items-center justify-between gap-3 px-5 pt-4">
          <h2 className="text-sm font-semibold text-ink">{title}</h2>
          {right && <div className="text-xs text-ink-3">{right}</div>}
        </header>
      )}
      <div className="px-5 pb-5 pt-3">{children}</div>
    </section>
  )
}

export function Loading({ what = 'Loading' }: { what?: string }) {
  return <p className="text-sm text-ink-3"><span className="inline-block animate-pulse">{what}…</span></p>
}

/** A failed live call is shown as a failure. Never replaced by fixtures. */
export function ErrorBox({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  return (
    <div role="alert" className="rounded-lg border border-bad/20 bg-bad-bg px-3.5 py-3 text-sm">
      <p className="font-medium text-bad">Couldn't load {error.path}</p>
      <p className="mt-0.5 text-ink-2">{error.message}</p>
      {onRetry && (
        <button onClick={onRetry} className="mt-2 rounded-md border border-line bg-surface px-2.5 py-1 text-xs font-medium text-ink hover:bg-canvas">
          Try again
        </button>
      )}
    </div>
  )
}

export function Unavailable({ children = 'Not available' }: { children?: ReactNode }) {
  return <span className="text-ink-3">{children}</span>
}

// --- Numbers ---------------------------------------------------------------------

export const usd = (n: number | null | undefined, digits = 2) => {
  if (n === null || n === undefined) return null
  const a = Math.abs(n)
  const s = a >= 1e9 ? `$${(a / 1e9).toFixed(digits)}B` : a >= 1e6 ? `$${(a / 1e6).toFixed(digits)}M` : a >= 1e3 ? `$${Math.round(a / 1e3)}K` : `$${a.toFixed(0)}`
  return n < 0 ? `−${s}` : s
}

export const pct = (n: number | null | undefined) => (n === null || n === undefined ? null : `${Math.round(n * 100)}%`)

// --- Condition (1-5) -----------------------------------------------------------------

const COND_DOT: Record<number, string> = { 1: 'bg-ok', 2: 'bg-ok', 3: 'bg-[#a1a1aa]', 4: 'bg-change', 5: 'bg-bad' }
const COND_TEXT = ['', 'Excellent', 'Good', 'Fair', 'Poor', 'Critical']

export function ConditionChip({ value }: { value: number | null }) {
  if (!value) return <Unavailable>—</Unavailable>
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-0.5 text-xs font-medium ${value === 5 ? 'border-bad/25 bg-bad-bg text-bad' : 'border-line bg-surface text-ink'}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${COND_DOT[value]}`} aria-hidden />
      {COND_TEXT[value]} <span className="text-ink-3">{value}/5</span>
    </span>
  )
}

// --- Review state --------------------------------------------------------------------

const STATE_STYLE: Record<ReviewStatus, string> = {
  proposed: 'border-change-line bg-change-bg text-change',
  accepted: 'border-ok/25 bg-ok-bg text-ok',
  rejected: 'border-line bg-canvas text-ink-3 line-through',
  deferred: 'border-accent/25 bg-accent-50 text-accent',
  escalated: 'border-bad/25 bg-bad-bg text-bad',
}
const STATE_WORD: Record<ReviewStatus, string> = {
  proposed: 'Needs review', accepted: 'Accepted', rejected: 'Rejected', deferred: 'Deferred', escalated: 'Escalated',
}

export function StateMark({ status }: { status: ReviewStatus; compact?: boolean }) {
  return (
    <span className={`inline-flex items-center whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-medium ${STATE_STYLE[status]}`}>
      {STATE_WORD[status]}
    </span>
  )
}

// --- Five-year envelope ----------------------------------------------------------------

export const ENVELOPE_USD = 900_000_000

/** Compact pill for the top bar; P4-B can pass the current plan's spend. */
export function EnvelopeBar({ planned, amendment, limit = ENVELOPE_USD }: { planned: number | null; amendment?: number | null; limit?: number }) {
  const p = planned === null ? 0 : Math.min(planned / limit, 1)
  const a = amendment ? Math.min(amendment / limit, 1 - p) : 0
  return (
    <div className="flex items-center gap-3 rounded-full border border-line bg-surface py-1 pl-3 pr-3.5 text-xs text-ink-2" title="Five-year capital envelope, FY2028–32 (simulated district context)">
      <span className="font-medium text-ink">Envelope</span>
      <span className="relative h-1.5 w-28 overflow-hidden rounded-full bg-line-soft" role="img" aria-label={planned === null ? 'No plan built yet' : `${usd(planned, 1)} of ${usd(limit, 0)} planned`}>
        <span className="absolute inset-y-0 left-0 rounded-full bg-accent transition-[width] duration-500 ease-out" style={{ width: `${p * 100}%` }} />
        {a > 0 && <span className="absolute inset-y-0 bg-change" style={{ left: `${p * 100}%`, width: `${a * 100}%` }} />}
      </span>
      <span className="tabular-nums">{planned === null ? 'No plan yet' : usd(planned, 1)} / <b className="font-medium text-ink">{usd(limit, 0)}</b></span>
    </div>
  )
}

// --- Buttons ---------------------------------------------------------------------------

export function Button({ children, variant = 'secondary', className = '', ...rest }: { children: ReactNode; variant?: 'primary' | 'secondary' | 'ghost'; className?: string; disabled?: boolean; onClick?: () => void; type?: 'button' | 'submit' }) {
  const v = {
    primary: 'bg-accent text-white shadow-card hover:bg-accent-hover',
    secondary: 'border border-line bg-surface text-ink shadow-card hover:bg-canvas',
    ghost: 'text-ink-2 hover:bg-line-soft hover:text-ink',
  }[variant]
  return (
    <button type="button" {...rest} className={`inline-flex h-9 items-center justify-center gap-1.5 rounded-lg px-3.5 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-45 ${v} ${className}`}>
      {children}
    </button>
  )
}
