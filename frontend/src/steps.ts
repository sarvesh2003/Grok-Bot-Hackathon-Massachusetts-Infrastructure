// The four stages of the workflow and hash navigation between them.
export type StepId = 'evidence' | 'review' | 'plan' | 'decision'

export const STEP_ORDER: StepId[] = ['evidence', 'review', 'plan', 'decision']

export function go(step: StepId) {
  window.location.hash = '#/' + step
  document.querySelector('main')?.scrollTo({ top: 0 })
}
