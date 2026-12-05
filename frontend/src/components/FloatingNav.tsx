// Bottom-right Back / Next control for the current stage.
import { useReview } from '../reviewStore'
import { usePlan, currentPlan } from '../planStore'
import { go, type StepId } from '../steps'
import { usePipelineNav } from './Pipeline'

const base = 'inline-flex h-[42px] items-center px-4 text-[14px] font-bold whitespace-nowrap'
const backCls = `${base} border-2 border-ink bg-white text-ink hover:bg-canvas`
const nextCls = (on: boolean) =>
  `${base} ${on ? 'bg-accent text-white hover:bg-accent-hover cursor-pointer' : 'bg-[#d9dde0] text-ink-3 cursor-not-allowed'}`

export default function FloatingNav({ step }: { step: StepId }) {
  const review = useReview()
  const plan = currentPlan(usePlan())
  const { request, modal } = usePipelineNav(step)
  const n = review.order.length

  let hint = ''
  let back: { label: string; onClick: () => void } | null = null
  let next: { label: string; enabled: boolean; onClick: () => void } | null = null

  if (step === 'evidence') {
    hint = n > 0 ? `${n} in review` : 'Add a correction to continue'
    next = { label: 'Next: review →', enabled: n > 0, onClick: () => go('review') }
  } else if (step === 'review') {
    hint = 'Confirm on this page when every item is decided'
    back = { label: '← Evidence', onClick: () => request('evidence') }
  } else if (step === 'plan') {
    hint = plan ? 'Plan ready' : 'Run the plan first'
    back = { label: '← Review', onClick: () => request('review') }
    next = { label: 'Next: decision →', enabled: !!plan, onClick: () => go('decision') }
  } else {
    back = { label: '← Plan', onClick: () => go('plan') }
  }

  return (
    <>
      <nav
        aria-label="Step navigation"
        className={`fixed bottom-6 right-6 z-40 flex items-center gap-3 border-2 border-ink bg-white p-2 shadow-[0_6px_20px_rgba(30,42,51,0.18)] ${hint ? 'pl-4' : ''}`}
      >
        {hint && <span className="max-w-[260px] text-[13px] leading-snug text-ink-2">{hint}</span>}
        {back && <button type="button" onClick={back.onClick} className={backCls}>{back.label}</button>}
        {next && (
          <button type="button" onClick={next.onClick} disabled={!next.enabled} className={nextCls(next.enabled)}>
            {next.label}
          </button>
        )}
      </nav>
      {modal}
    </>
  )
}
