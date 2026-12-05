// Step 2: Review. One card per added correction; each keeps its own decision and comment (team rule: no bulk approve).
import { useState } from 'react'
import { ConditionChip, StateMark } from '../components/ui'
import { TextModal } from '../components/Modal'
import { removeFromReview, setComment, setDecision, setReviewer, useReview, type Decision } from '../reviewStore'

const CHOICES: { d: Decision; label: string }[] = [
  { d: 'accepted', label: 'Accept' }, { d: 'rejected', label: 'Reject' }, { d: 'deferred', label: 'Defer' }, { d: 'escalated', label: 'Escalate' },
]

export default function ReviewScreen({ error }: { error?: string | null }) {
  const r = useReview()
  const [reviewerOpen, setReviewerOpen] = useState(false)
  const [commentFor, setCommentFor] = useState<string | null>(null)
  const items = r.order.map((id) => r.items[id]).filter(Boolean)
  const editing = commentFor ? r.items[commentFor] : null

  return (
    <div className="mx-auto max-w-[1100px] px-6 pb-32 pt-6">
      <div className="flex flex-wrap items-center gap-4">
        <h1 className="text-[30px] font-black tracking-[-0.02em]">Review {items.length} correction{items.length === 1 ? '' : 's'}</h1>
        <button type="button" onClick={() => setReviewerOpen(true)}
          className={`h-9 px-3 text-sm font-bold ${r.reviewer ? 'border-2 border-ink bg-surface' : 'border-2 border-dashed border-accent text-accent hover:bg-change-bg'}`}>
          {r.reviewer ? <>Reviewer: {r.reviewer} <span aria-hidden>✎</span></> : '+ Add reviewer'}
        </button>
        {r.confirmed && <span className="bg-ok px-2 py-1 text-xs font-bold text-white">✓ Confirmed</span>}
      </div>
      <p className="mt-1 text-sm text-ink-3">Each correction gets its own decision and its own comment.</p>
      {error && <div role="alert" className="mt-4 border-2 border-accent bg-change-bg px-4 py-3 text-sm font-semibold text-accent">{error}</div>}

      {items.length === 0 && <p className="mt-8 text-[15px] text-ink-2">Nothing in review yet. Go back to Evidence and add schools.</p>}
      <ul className="mt-5 space-y-3">
        {items.map((it) => (
          <li key={it.o.id} className="grid grid-cols-[minmax(0,1fr)_340px] border-2 border-ink bg-surface">
            <div className="px-5 py-4">
              <div className="flex flex-wrap items-center gap-2"><StateMark status={it.o.status} /><span className="text-xs text-ink-3">{it.o.building_id}</span></div>
              <h2 className="mt-1.5 text-lg font-extrabold leading-tight">{it.name}</h2>
              <p className="text-sm font-semibold text-ink-2">{it.o.system}</p>
              <p className="mt-2 inline-flex items-center gap-2 border-2 border-ink px-2 py-1 text-sm font-semibold">
                <ConditionChip value={it.o.original ? Number(it.o.original) : null} /> → <ConditionChip value={it.o.proposed_condition} />
                {it.o.proposed_cost_line === 'replacement' && <span className="text-accent">replacement</span>}
              </p>
              <p className="mt-2 line-clamp-3 text-sm text-ink-2">{it.o.reason}</p>
              <p className="mt-1 text-xs text-ink-3">{it.o.evidence_ids.length} cited source{it.o.evidence_ids.length === 1 ? '' : 's'} · Uncertainty: {it.o.uncertainty}</p>
            </div>
            <div className="space-y-2.5 border-l-2 border-ink bg-canvas px-4 py-4">
              <div role="radiogroup" aria-label={`Decision for ${it.name}, ${it.o.system}`} className="grid grid-cols-4 border-2 border-ink bg-surface">
                {CHOICES.map(({ d, label }) => (
                  <button key={d} type="button" role="radio" aria-checked={it.decision === d} disabled={r.confirmed}
                    onClick={() => setDecision(it.o.id, d)}
                    className={`h-9 text-[13px] font-bold disabled:opacity-60 ${it.decision === d ? (d === 'accepted' ? 'bg-ok text-white' : 'bg-ink text-white') : 'hover:bg-canvas'}`}>{label}</button>
                ))}
              </div>
              <button type="button" onClick={() => setCommentFor(it.o.id)} disabled={r.confirmed}
                className={`block w-full px-3 py-2 text-left text-sm ${it.comment ? 'border-2 border-ink bg-surface' : 'border-2 border-dashed border-accent font-bold text-accent'}`}>
                {it.comment ? <><span className="text-xs font-bold text-ink-3">Comment ✎</span><span className="block truncate">{it.comment}</span></> : '+ Comment (required)'}
              </button>
              {!r.confirmed && <button type="button" onClick={() => removeFromReview([it.o.id])} className="text-xs font-bold text-ink-2 underline underline-offset-4 hover:text-ink">Remove from review</button>}
            </div>
          </li>
        ))}
      </ul>

      {reviewerOpen && <TextModal title="Reviewer" label="Your name (goes in the audit log)" initial={r.reviewer} onSave={setReviewer} onClose={() => setReviewerOpen(false)} />}
      {editing && <TextModal title={`Comment: ${editing.name}`} label={`${editing.o.system} · reason for the audit log`} initial={editing.comment} multiline
        onSave={(v) => setComment(editing.o.id, v)} onClose={() => setCommentFor(null)} />}
    </div>
  )
}
