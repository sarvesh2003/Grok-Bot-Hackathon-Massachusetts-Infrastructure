// API client. Two modes, never mixed:
//  - LIVE (default): calls the backend. A failed call surfaces as an error. It never falls back to fixtures.
//  - MOCK (VITE_MOCK=1 or ?mock in the URL): serves fixtures/ and the UI shows a MOCK badge.
import { useCallback, useEffect, useState } from 'react'
import type {
  BuildingProfile, CalculationRecord, EvidenceRecord, InvestmentOption, OverrideProposal,
  PlanningSnapshot, PortfolioResult, PublicConcern, ReviewRequest, ScenarioComparison,
} from './types'

export const IS_MOCK =
  import.meta.env.VITE_MOCK === '1' || new URLSearchParams(window.location.search).has('mock')
const API_BASE: string = import.meta.env.VITE_API_URL ?? ''

export class ApiError extends Error {
  status: number | null
  path: string
  constructor(path: string, status: number | null, message: string) {
    super(message)
    this.path = path
    this.status = status
  }
}

// ---------------------------------------------------------------------------
// Mock mode: fixtures from the repo's fixtures/ folder
// ---------------------------------------------------------------------------

const files = import.meta.glob('../../fixtures/*.json', { eager: true, import: 'default' }) as Record<string, unknown>
const fx = <T,>(name: string): T => {
  const hit = Object.entries(files).find(([k]) => k.endsWith(`/${name}`))
  if (!hit) throw new ApiError(name, null, `MOCK: no fixture ${name}`)
  return structuredClone(hit[1]) as T
}

// In-memory state so mock reviews persist while the page is open.
const mockOverrides: OverrideProposal[] = [fx<OverrideProposal>('override_proposal_techboston.json')]

function mockRoute(method: string, path: string, body?: unknown): unknown {
  const url = new URL(path, 'http://mock')
  const p = url.pathname
  const qs = url.searchParams
  const byBuilding = <T extends { building_id: string | null }>(xs: T[]) =>
    qs.get('building_id') ? xs.filter((x) => x.building_id === qs.get('building_id')) : xs

  if (method === 'GET' && p === '/api/buildings') return fx<BuildingProfile[]>('building_profiles.json')
  if (method === 'GET' && p.startsWith('/api/buildings/')) {
    const id = decodeURIComponent(p.split('/').pop()!)
    const b = fx<BuildingProfile[]>('building_profiles.json').find((x) => x.building_id === id)
    if (!b) throw new ApiError(path, 404, `MOCK: no fixture for building ${id}`)
    return b
  }
  if (method === 'GET' && p === '/api/concerns') return fx<PublicConcern[]>('public_concerns.json')
  if (method === 'GET' && p === '/api/evidence') {
    let ev = byBuilding(fx<EvidenceRecord[]>('evidence_techboston.json'))
    if (qs.get('system')) ev = ev.filter((e) => e.system === qs.get('system'))
    return ev
  }
  if (method === 'GET' && p === '/api/conflicts') return byBuilding(structuredClone(mockOverrides))
  if (method === 'POST' && p.match(/^\/api\/overrides\/[^/]+\/review$/)) {
    const id = decodeURIComponent(p.split('/')[3])
    const o = mockOverrides.find((x) => x.id === id)
    if (!o) throw new ApiError(path, 404, `MOCK: no override ${id}`)
    Object.assign(o, body as ReviewRequest, { reviewed_at: new Date().toISOString() })
    return structuredClone(o)
  }
  if (method === 'POST' && p === '/api/demo/reset') {
    mockOverrides.splice(0, mockOverrides.length, fx<OverrideProposal>('override_proposal_techboston.json'))
    return { backup: null, open_corrections: structuredClone(mockOverrides) }
  }
  if (method === 'GET' && p === '/api/snapshots') return fx<PlanningSnapshot[]>('snapshots.json')
  if (method === 'POST' && p === '/api/snapshots') return fx<PlanningSnapshot[]>('snapshots.json')[1]
  if (method === 'GET' && p === '/api/options') {
    const corrected = (qs.get('snapshot_id') ?? '').startsWith('snap-rev')
    return fx<InvestmentOption[]>(`investment_options_BPS-124_${corrected ? 'corrected' : 'raw'}.json`)
  }
  if (method === 'POST' && p === '/api/portfolio') return fx<PortfolioResult>('portfolio_result_illustrative.json')
  if (method === 'POST' && p === '/api/compare') return fx<ScenarioComparison>('scenario_comparison_techboston.json')
  if (method === 'GET' && p.startsWith('/api/calculations/')) return fx<CalculationRecord>('calculation_record_techboston_delta.json')
  throw new ApiError(path, 404, `MOCK: no fixture for ${method} ${p}`)
}

// ---------------------------------------------------------------------------
// Public client
// ---------------------------------------------------------------------------

// The hosted demo protects actions that change data with a shared passcode (server env DEMO_PASSCODE).
const PASS_KEY = 'demoPasscode'

async function request<T>(method: string, path: string, body?: unknown, retried = false): Promise<T> {
  if (IS_MOCK) {
    await new Promise((r) => setTimeout(r, 120)) // make loading states visible
    return mockRoute(method, path, body) as T
  }
  const headers: Record<string, string> = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const pass = localStorage.getItem(PASS_KEY)
  if (method !== 'GET' && pass) headers['X-Demo-Passcode'] = pass
  let res: Response
  try {
    res = await fetch(API_BASE + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  } catch (e) {
    throw new ApiError(path, null, `Backend unreachable (${(e as Error).message})`)
  }
  if (res.status === 401 && method !== 'GET' && !retried) {
    const entered = window.prompt('This hosted demo needs the team passcode to change data.\nPasscode:')
    if (entered) {
      localStorage.setItem(PASS_KEY, entered.trim())
      return request<T>(method, path, body, true)
    }
  }
  if (!res.ok) {
    let detail = res.statusText
    try { detail = (await res.json()).detail ?? detail } catch { /* not JSON */ }
    throw new ApiError(path, res.status, `${res.status} ${detail}`)
  }
  return (await res.json()) as T
}

export const api = {
  get: <T,>(path: string) => request<T>('GET', path),
  post: <T,>(path: string, body: unknown) => request<T>('POST', path, body),
  reviewOverride: (id: string, body: ReviewRequest) =>
    request<OverrideProposal>('POST', `/api/overrides/${encodeURIComponent(id)}/review`, body),
  /** Hosted demo only (server needs DEMO_PASSCODE): moves the app DB aside (backup kept) and re-seeds open corrections. */
  resetDemo: () => request<DemoResetResult>('POST', '/api/demo/reset', {}),
}

export interface DemoResetResult {
  backup: string | null
  open_corrections: { id: string; building_id: string; system: string; status: string }[]
}

export interface ApiState<T> {
  data: T | null
  error: ApiError | null
  loading: boolean
  reload: () => void
}

/** GET a path and keep it in state. Pass null to skip. */
export function useApi<T>(path: string | null): ApiState<T> {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  const [loading, setLoading] = useState(false)
  const [tick, setTick] = useState(0)
  const reload = useCallback(() => setTick((t) => t + 1), [])

  useEffect(() => {
    if (!path) return
    let live = true
    setLoading(true)
    setError(null)
    api.get<T>(path)
      .then((d) => { if (live) setData(d) })
      .catch((e) => { if (live) { setData(null); setError(e instanceof ApiError ? e : new ApiError(path, null, String(e))) } })
      .finally(() => { if (live) setLoading(false) })
    return () => { live = false }
  }, [path, tick])

  return { data, error, loading, reload }
}
