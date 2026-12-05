// 3D map (P4): MapLibre + OpenFreeMap vector tiles, OSM building heights extruded.
// Selecting a school flies in, tilts, and paints that school's real footprint brick red.
// If WebGL or the style fails, onFail() lets the parent fall back to the 2D Leaflet map.
import * as maplibregl from 'maplibre-gl'
import type { GeoJSONSource, Map as MlMap, Marker } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
// In a production bundle MapLibre cannot find its worker next to itself; emit it as an asset and point at it.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { useEffect, useRef } from 'react'
import type { MapSchool } from './SchoolMap'

maplibregl.setWorkerUrl(workerUrl)

const STYLE = 'https://tiles.openfreemap.org/styles/positron'
const BRICK = '#8f2d1f'
const SLATE = '#1e2a33'
const EMPTY: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] }

function inRing(pt: [number, number], ring: number[][]): boolean {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j]
    if ((yi > pt[1]) !== (yj > pt[1]) && pt[0] < ((xj - xi) * (pt[1] - yi)) / (yj - yi) + xi) inside = !inside
  }
  return inside
}

/** Tiles can merge many buildings into one MultiPolygon: keep only the part under the school's point (else the nearest). */
function footprintAt(geom: GeoJSON.Geometry, pt: [number, number]): GeoJSON.Polygon | null {
  const polys: number[][][][] = geom.type === 'Polygon' ? [geom.coordinates] : geom.type === 'MultiPolygon' ? geom.coordinates : []
  if (!polys.length) return null
  const hit = polys.find((p) => inRing(pt, p[0]))
  if (hit) return { type: 'Polygon', coordinates: hit }
  const d = (p: number[][][]) => Math.min(...p[0].map(([x, y]) => (x - pt[0]) ** 2 + (y - pt[1]) ** 2))
  return { type: 'Polygon', coordinates: [...polys].sort((a, b) => d(a) - d(b))[0] }
}

function markerEl(s: MapSchool, selected: boolean): HTMLElement {
  const size = s.kind === 'open' ? 24 : s.kind === 'asked' ? 18 : Math.round(8 + Math.min(Math.sqrt(s.b.enrollment_sy2026 ?? 200) / 3.4, 11))
  const el = document.createElement('button')
  el.type = 'button'
  el.setAttribute('aria-label', s.b.name)
  el.style.cssText = `width:${size}px;height:${size}px;padding:0;cursor:pointer;box-sizing:border-box;border:${s.kind === 'none' ? 2 : 3}px solid #fff;` +
    (s.kind === 'open' ? `background:${BRICK};border-radius:50%;` : s.kind === 'asked' ? `background:${SLATE};transform:rotate(45deg);` : 'background:#8b959c;border-radius:50%;') +
    (selected ? `box-shadow:0 0 0 3px ${SLATE};` : '')
  return el
}

function labelEl(text: string): HTMLElement {
  const el = document.createElement('div')
  el.textContent = text
  el.style.cssText = `background:${SLATE};color:#fff;font:700 13px 'Libre Franklin',sans-serif;padding:6px 10px;white-space:nowrap;pointer-events:none;transform:translate(18px,0)`
  return el
}

export default function SchoolMap3D({ schools, selected, onSelect, onFail }: { schools: MapSchool[]; selected: string | null; onSelect: (id: string) => void; onFail: () => void }) {
  const el = useRef<HTMLDivElement>(null)
  const map = useRef<MlMap | null>(null)
  const markers = useRef<Marker[]>([])
  const ready = useRef(false)
  const fitted = useRef(false)
  const pending = useRef<(() => void)[]>([])
  const whenReady = (fn: () => void) => { if (ready.current) fn(); else pending.current.push(fn) }

  // Create the map once.
  useEffect(() => {
    if (!el.current || map.current) return
    let m: MlMap
    try {
      m = new maplibregl.Map({ container: el.current, style: STYLE, center: [-71.085, 42.315], zoom: 11.2, pitch: 0, attributionControl: { compact: true } })
    } catch { onFail(); return }
    map.current = m
    m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'bottom-right')
    const timer = window.setTimeout(() => { if (!ready.current) onFail() }, 12000)
    m.on('error', (e) => { if (!ready.current) { console.warn('3D map failed', e.error); onFail() } })
    m.on('load', () => {
      ready.current = true
      window.clearTimeout(timer)
      // Grey extruded city; the school's footprint gets its own brick layer on top.
      m.addLayer({
        id: 'si-buildings-3d', type: 'fill-extrusion', source: 'openmaptiles', 'source-layer': 'building', minzoom: 13,
        paint: {
          'fill-extrusion-color': '#d9dcdf',
          'fill-extrusion-height': ['coalesce', ['get', 'render_height'], 8],
          'fill-extrusion-base': ['coalesce', ['get', 'render_min_height'], 0],
          'fill-extrusion-opacity': 0.92,
        },
      })
      m.addSource('si-school', { type: 'geojson', data: EMPTY })
      m.addLayer({
        id: 'si-school-3d', type: 'fill-extrusion', source: 'si-school',
        paint: { 'fill-extrusion-color': BRICK, 'fill-extrusion-height': ['coalesce', ['get', 'h'], 14], 'fill-extrusion-base': 0, 'fill-extrusion-opacity': 0.95 },
      })
      pending.current.splice(0).forEach((fn) => fn())
    })
    return () => { window.clearTimeout(timer); m.remove(); map.current = null; ready.current = false }
  }, [onFail])

  // Markers and labels.
  useEffect(() => {
    const m = map.current
    if (!m) return
    const draw = () => {
      markers.current.forEach((mk) => mk.remove())
      markers.current = []
      const order = { none: 0, asked: 1, open: 2 } as const
      for (const s of [...schools].sort((a, b) => order[a.kind] - order[b.kind])) {
        if (s.b.lat == null || s.b.lon == null) continue
        const e = markerEl(s, s.b.building_id === selected)
        e.addEventListener('click', (ev) => { ev.stopPropagation(); onSelect(s.b.building_id) })
        markers.current.push(new maplibregl.Marker({ element: e }).setLngLat([s.b.lon, s.b.lat]).addTo(m))
        if (s.kind !== 'none' || s.b.building_id === selected) {
          const text = s.kind === 'open' ? `${s.b.name} · ${s.open} correction${s.open > 1 ? 's' : ''}` : s.kind === 'asked' ? `${s.b.name} · asked ${s.asked}×` : s.b.name
          markers.current.push(new maplibregl.Marker({ element: labelEl(text), anchor: 'left' }).setLngLat([s.b.lon, s.b.lat]).addTo(m))
        }
      }
      if (!fitted.current && !selected) {
        const pts = schools.filter((s) => s.b.lat != null && s.b.lon != null)
        if (pts.length > 3) {
          const b = new maplibregl.LngLatBounds()
          pts.forEach((s) => b.extend([s.b.lon!, s.b.lat!]))
          m.fitBounds(b, { padding: 60, duration: 0 })
          fitted.current = true
        }
      }
    }
    whenReady(draw)
  }, [schools, selected, onSelect])

  // Fly to the selected school and paint its real footprint.
  useEffect(() => {
    const m = map.current
    const s = schools.find((x) => x.b.building_id === selected)
    if (!m || !s || s.b.lat == null || s.b.lon == null) return
    const go = () => {
      const center: [number, number] = [s.b.lon!, s.b.lat!]
      m.flyTo({ center, zoom: 17.2, pitch: 62, bearing: -28, speed: 0.9, curve: 1.4, essential: true })
      m.once('idle', () => {
        const pt = m.project(center)
        const box: [[number, number], [number, number]] = [[pt.x - 14, pt.y - 14], [pt.x + 14, pt.y + 14]]
        const hits = m.queryRenderedFeatures(box, { layers: ['si-buildings-3d'] })
        const src = m.getSource('si-school') as GeoJSONSource | undefined
        if (!src) return
        // Prefer the footprint that actually contains the school's point.
        const parts = hits.map((f) => ({ f, poly: footprintAt(f.geometry, center) })).filter((x) => x.poly)
        const best = parts.find((x) => inRing(center, x.poly!.coordinates[0])) ?? parts[0]
        src.setData(best ? { type: 'FeatureCollection', features: [{ type: 'Feature', geometry: best.poly!, properties: { h: (Number(best.f.properties?.render_height) || 12) + 0.5 } }] } : EMPTY)
      })
    }
    whenReady(go)
  }, [selected, schools])

  // MapLibre styles its container as position:relative, so the absolute box is a wrapper.
  return <div className="absolute inset-0"><div ref={el} className="h-full w-full" aria-label="3D map of Boston Public Schools buildings" /></div>
}
