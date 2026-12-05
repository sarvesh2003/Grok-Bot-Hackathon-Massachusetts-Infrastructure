// Map of BPS buildings (P4). Leaflet with a quiet grey basemap; markers carry state by shape AND color.
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { useEffect, useRef } from 'react'
import type { BuildingProfile } from '../types'

export type MarkerKind = 'open' | 'asked' | 'none'

export interface MapSchool { b: BuildingProfile; kind: MarkerKind; open: number; asked: number }

const BOSTON: L.LatLngExpression = [42.315, -71.085]

function icon(kind: MarkerKind, enrolled: number | null, selected: boolean): L.DivIcon {
  const size = kind === 'open' ? 26 : kind === 'asked' ? 20 : Math.round(8 + Math.min(Math.sqrt(enrolled ?? 200) / 3.2, 12))
  const ring = selected ? 'box-shadow:0 0 0 4px #fff,0 0 0 7px #1e2a33;' : ''
  const body =
    kind === 'open' ? `background:#8f2d1f;border:3px solid #fff;border-radius:50%;${ring}`
    : kind === 'asked' ? `background:#1e2a33;border:3px solid #fff;transform:rotate(45deg);${ring}`
    : `background:#8b959c;border:2px solid #fff;border-radius:50%;opacity:.9;${ring}`
  return L.divIcon({ className: '', iconSize: [size, size], iconAnchor: [size / 2, size / 2], html: `<span style="display:block;width:${size}px;height:${size}px;box-sizing:border-box;${body}"></span>` })
}

export default function SchoolMap({ schools, selected, onSelect }: { schools: MapSchool[]; selected: string | null; onSelect: (id: string) => void }) {
  const el = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const layer = useRef<L.LayerGroup | null>(null)
  const fitted = useRef(false)

  useEffect(() => {
    if (!el.current || map.current) return
    map.current = L.map(el.current, { zoomControl: true, attributionControl: true, scrollWheelZoom: true }).setView(BOSTON, 12)
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors', maxZoom: 19,
    }).addTo(map.current)
    map.current.zoomControl.setPosition('bottomright')
    layer.current = L.layerGroup().addTo(map.current)
    return () => { map.current?.remove(); map.current = null }
  }, [])

  useEffect(() => {
    const m = map.current, g = layer.current
    if (!m || !g) return
    g.clearLayers()
    const pts: L.LatLngExpression[] = []
    // Draw quiet schools first so open ones sit on top.
    const order = { none: 0, asked: 1, open: 2 } as const
    for (const s of [...schools].sort((a, b) => order[a.kind] - order[b.kind])) {
      if (s.b.lat == null || s.b.lon == null) continue
      const ll: L.LatLngExpression = [s.b.lat, s.b.lon]
      pts.push(ll)
      const mk = L.marker(ll, { icon: icon(s.kind, s.b.enrollment_sy2026, s.b.building_id === selected), keyboard: true, title: s.b.name, riseOnHover: true })
      mk.on('click', () => onSelect(s.b.building_id))
      const label = s.kind === 'open' ? `${s.b.name} · ${s.open} correction${s.open > 1 ? 's' : ''}` : s.kind === 'asked' ? `${s.b.name} · asked ${s.asked}×` : s.b.name
      mk.bindTooltip(label, { className: 'si-tip', direction: 'right', offset: [14, 0], permanent: s.kind !== 'none' })
      mk.addTo(g)
    }
    if (!fitted.current && pts.length > 3) { m.fitBounds(L.latLngBounds(pts), { padding: [40, 40] }); fitted.current = true }
  }, [schools, selected, onSelect])

  return <div ref={el} className="absolute inset-0 [&_.leaflet-tile-pane]:[filter:grayscale(1)_contrast(.85)_brightness(1.08)]" aria-label="Map of Boston Public Schools buildings" />
}
