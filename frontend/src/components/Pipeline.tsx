// CI/CD-style stage band: Evidence -> Review -> Plan -> Decision.
import { useState, type ReactNode } from 'react'
import { useReview, resetReview, setConfirmed } from '../reviewStore'
import { usePlan, setPlan, currentPlan } from '../planStore'
import { ConfirmModal } from './Modal'
import { usd } from './ui'
import { go, STEP_ORDER, type StepId } from '../steps'

const CLEARED_PLAN = { raw: null, corrected: null, comparison: null, correctedSnapshotId: null }

/** Navigation that guards going back after the review is confirmed. */
export function usePipelineNav(step: StepId): { request: (target: StepId) => void; modal: ReactNode } {
  const review = useReview()
  const [pending, setPending] = useState<StepId | null>(null)

  const request = (target: StepId) => {
    if (target === step) return
    const from = STEP_ORDER.indexOf(step)
    const to = STEP_ORDER.indexOf(target)
    if (review.confirmed && to < from) {
      if (target === 'evidence') { setPending('evidence'); return }
      if (target === 'review' && (step === 'plan' || step === 'decision')) { setPending('review'); return }
    }
    go(target)
  }

  let modal: ReactNode = null
  if (pending === 'evidence') {
    modal = (
      <ConfirmModal
        title="Start over from Evidence?"
        text="Your selections, review decisions and the plan will be cleared."
        okLabel="Clear and start over"
        onOk={() => { resetReview(); setPlan(CLEARED_PLAN); go('evidence') }}
        onClose={() => setPending(null)}
      />
    )
  } else if (pending === 'review') {
    modal = (
      <ConfirmModal
        title="Reopen the review?"
        text="The plan built on this review will be cleared. Your selections and decisions stay."
        okLabel="Reopen the review"
        onOk={() => { setConfirmed(false); setPlan(CLEARED_PLAN); go('review') }}
        onClose={() => setPending(null)}
      />
    )
  }
  return { request, modal }
}

const LABELS: Record<StepId, string> = { evidence: 'Evidence', review: 'Review', plan: 'Plan', decision: 'Decision' }

export default function Pipeline({ step }: { step: StepId }) {
  const review = useReview()
  const plan = currentPlan(usePlan())
  const { request, modal } = usePipelineNav(step)
  const n = review.order.length
  const undecided = review.order.filter((id) => !review.items[id]?.decision).length

  const status: Record<StepId, string> = {
    evidence: n > 0 ? `${n} selected` : 'pick corrections',
    review: review.confirmed ? 'confirmed' : n > 0 ? `${undecided} to decide` : 'nothing yet',
    plan: plan ? `${usd(plan.spend_usd, 1)} · ${plan.selected.length} schools` : 'not run',
    decision: 'approve the plan',
  }
  const done: Record<StepId, boolean> = {
    evidence: n > 0 && step !== 'evidence',
    review: review.confirmed,
    plan: !!plan && step !== 'plan',
    decision: false,
  }
  const reach = plan ? 3 : review.confirmed ? 2 : n > 0 ? 1 : 0

  return (
    <nav aria-label="Workflow" className="flex h-16 shrink-0 items-center border-b border-line bg-white px-6">
      <ol className="flex w-full max-w-[920px] items-center">
        {STEP_ORDER.map((id, i) => {
          const current = id === step
          const isDone = done[id] && !current
          const disabled = i > reach && !current
          const dot = isDone
            ? 'bg-ok border-ok text-white'
            : current
              ? 'bg-accent border-accent text-white'
              : 'bg-white border-line text-ink-3'
          return (
            <li key={id} className={`flex items-center ${i > 0 ? 'flex-1' : ''}`}>
              {i > 0 && (
                <span aria-hidden="true" className={`mx-3 h-[3px] min-w-6 flex-1 ${done[STEP_ORDER[i - 1]] ? 'bg-ok' : 'bg-line'}`} />
              )}
              <button
                type="button"
                onClick={() => request(id)}
                disabled={disabled}
                aria-current={current ? 'step' : undefined}
                className={`group flex items-center gap-2.5 py-1 pr-1 text-left ${disabled ? 'cursor-not-allowed opacity-50' : 'cursor-pointer'}`}
              >
                <span className={`grid h-[30px] w-[30px] shrink-0 place-items-center rounded-full border-2 text-[13px] font-black ${dot}`}>
                  {isDone ? '✓' : i + 1}
                </span>
                <span className="flex flex-col leading-tight">
                  <span className={`text-[14px] font-bold ${current ? 'text-ink' : 'text-ink-2'} ${!disabled && !current ? 'group-hover:underline' : ''}`}>{LABELS[id]}</span>
                  <span className={`whitespace-nowrap text-[12px] ${isDone ? 'text-ok' : 'text-ink-3'}`}>{status[id]}</span>
                </span>
              </button>
            </li>
          )
        })}
      </ol>
      {modal}
    </nav>
  )
}
