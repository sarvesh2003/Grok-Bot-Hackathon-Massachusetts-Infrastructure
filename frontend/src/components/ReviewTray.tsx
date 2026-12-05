// Bottom-left tray listing what is in review, with jump-to-school and remove.
import { useState } from 'react'
import { useReview, removeFromReview } from '../reviewStore'
import { setSelectedBuilding, requestFocus } from '../focusStore'
import { go, type StepId } from '../steps'

const shadow = 'shadow-[0_6px_20px_rgba(30,42,51,0.18)]'

function ListIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" fill="none" aria-hidden="true">
      <path d="M6 4h10M6 9h10M6 14h10" stroke="currentColor" strokeWidth="2" />
      <rect x="1" y="3" width="2" height="2" fill="currentColor" />
      <rect x="1" y="8" width="2" height="2" fill="currentColor" />
      <rect x="1" y="13" width="2" height="2" fill="currentColor" />
    </svg>
  )
}

function CloseIcon({ size = 14 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 14 14" fill="none" aria-hidden="true">
      <path d="M2 2l10 10M12 2L2 12" stroke="currentColor" strokeWidth="2" />
    </svg>
  )
}

export default function ReviewTray({ step }: { step: StepId }) {
  const review = useReview()
  const [open, setOpen] = useState(false)
  if (step === 'plan' || step === 'decision') return null
  const n = review.order.length

  return (
    <div className="fixed bottom-6 left-6 z-40 flex flex-col items-start">
      {open && (
        <div id="review-tray-panel" role="region" aria-label="In review" className={`mb-2 flex max-h-[60vh] w-[340px] flex-col border-2 border-ink bg-white ${shadow}`}>
          <div className="flex h-11 shrink-0 items-center justify-between border-b border-line pl-4 pr-1.5">
            <h2 className="text-[14px] font-black text-ink">In review · {n}</h2>
            <button type="button" aria-label="Close" onClick={() => setOpen(false)} className="grid h-8 w-8 place-items-center text-ink-2 hover:bg-canvas hover:text-ink">
              <CloseIcon />
            </button>
          </div>
          {n === 0 ? (
            <p className="px-4 py-5 text-[13px] leading-snug text-ink-3">
              Nothing yet. Use {'“'}+ Add to review{'”'} on a school, or {'“'}Add all{'”'}.
            </p>
          ) : (
            <ul className="min-h-0 flex-1 overflow-y-auto">
              {review.order.map((id) => {
                const it = review.items[id]
                if (!it) return null
                return (
                  <li key={id} className="flex items-center border-b border-line-soft last:border-b-0">
                    <button
                      type="button"
                      onClick={() => { setSelectedBuilding(it.o.building_id); requestFocus(it.o.building_id); go('evidence') }}
                      className="flex min-w-0 flex-1 items-center gap-3 py-2.5 pl-4 pr-2 text-left hover:bg-canvas"
                    >
                      <span aria-hidden="true" className="h-2.5 w-2.5 shrink-0 bg-accent" />
                      <span className="flex min-w-0 flex-col leading-tight">
                        <span className="truncate text-[14px] font-bold text-ink">{it.name}</span>
                        <span className="truncate text-[12px] text-ink-3">{it.o.system}</span>
                      </span>
                    </button>
                    <button
                      type="button"
                      aria-label="Remove from review"
                      onClick={() => removeFromReview([id])}
                      className="mr-1.5 grid h-8 w-8 shrink-0 place-items-center text-ink-3 hover:bg-bad-bg hover:text-bad"
                    >
                      <CloseIcon size={12} />
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
          <div className="shrink-0 border-t border-line p-2">
            <button type="button" onClick={() => go('review')} className="flex h-[42px] w-full items-center justify-center bg-ink text-[14px] font-bold text-white hover:bg-ink-2">
              Go to review →
            </button>
          </div>
        </div>
      )}
      <button
        type="button"
        aria-expanded={open}
        aria-controls="review-tray-panel"
        onClick={() => setOpen((v) => !v)}
        className={`flex h-12 items-center gap-2.5 border-2 border-ink px-4 text-[14px] font-bold ${shadow} ${open ? 'bg-ink text-white' : 'bg-white text-ink hover:bg-canvas'}`}
      >
        <ListIcon />
        <span>In review</span>
        <span className={`grid h-6 min-w-6 place-items-center px-1.5 text-[12px] font-black tabular-nums ${n > 0 ? 'bg-accent text-white' : 'bg-line-soft text-ink-3'}`}>{n}</span>
      </button>
    </div>
  )
}
