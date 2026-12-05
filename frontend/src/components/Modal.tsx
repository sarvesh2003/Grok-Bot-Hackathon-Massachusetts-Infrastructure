// In-page modal (never window.confirm / alert). Accessible: role="dialog", aria-modal, focus on the first field.
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Button } from './ui'

export function Modal({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = box.current?.querySelector<HTMLElement>('input, textarea, button')
    el?.focus()
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="fixed inset-0 z-[3000] grid place-items-center bg-ink/40 p-4" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div ref={box} role="dialog" aria-modal="true" aria-label={title} className="w-full max-w-[460px] border-2 border-ink bg-surface p-5">
        <h2 className="text-lg font-black">{title}</h2>
        <div className="mt-3">{children}</div>
      </div>
    </div>
  )
}

export function TextModal({ title, label, initial, multiline, onSave, onClose }: {
  title: string; label: string; initial: string; multiline?: boolean; onSave: (v: string) => void; onClose: () => void
}) {
  const [v, setV] = useState(initial)
  const ok = v.trim().length > 1
  const field = 'mt-1.5 w-full border-2 border-ink bg-surface px-3 py-2 text-[15px] font-normal focus:outline-none focus:ring-2 focus:ring-accent/30'
  return (
    <Modal title={title} onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); if (ok) { onSave(v.trim()); onClose() } }}>
        <label className="block text-[13px] font-bold">{label}
          {multiline
            ? <textarea value={v} onChange={(e) => setV(e.target.value)} rows={4} className={field} />
            : <input value={v} onChange={(e) => setV(e.target.value)} className={`${field} h-11`} />}
        </label>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" disabled={!ok}>Save</Button>
        </div>
      </form>
    </Modal>
  )
}

export function ConfirmModal({ title, text, okLabel, onOk, onClose }: { title: string; text: string; okLabel: string; onOk: () => void; onClose: () => void }) {
  return (
    <Modal title={title} onClose={onClose}>
      <p className="text-[15px] text-ink-2">{text}</p>
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>Cancel</Button>
        <button type="button" onClick={() => { onOk(); onClose() }} className="inline-flex h-11 items-center px-4 text-sm font-bold text-white bg-[#b3261e] hover:bg-[#8f1d17]">{okLabel}</button>
      </div>
    </Modal>
  )
}
