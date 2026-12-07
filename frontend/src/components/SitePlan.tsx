import { useMemo } from 'react'
import type { SiteFeature, SitePlan as Plan } from '../api'

type XY = [number, number]

function projector(plan: Plan) {
  const [lat0, lon0] = plan.center
  const k = Math.cos((lat0 * Math.PI) / 180)
  return ([lat, lon]: [number, number]): XY => [(lon - lon0) * 111320 * k, -(lat - lat0) * 110540]
}
const path = (pts: XY[], close: boolean) => pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join('') + (close ? 'Z' : '')

const ROAD_W: Record<string, number> = {
  motorway: 18, trunk: 16, primary: 14, secondary: 12, tertiary: 10, residential: 7, unclassified: 6, living_street: 6, pedestrian: 6,
}

/** Генплан: застройка, улицы, вода и зелень из OSM в радиусе ~250 м, объект выделен. */
export function SitePlanDrawing({ plan, targetId, title }: { plan: Plan; targetId: string | null; title: string }) {
  const { layers, box, target } = useMemo(() => {
    const p = projector(plan)
    const [w, s, e, n] = plan.bbox
    const a = p([n, w]), b = p([s, e])
    const pr = (f: SiteFeature) => f.geom.map(p)
    const closed = (f: SiteFeature) => f.geom.length > 3 && f.geom[0][0] === f.geom[f.geom.length - 1][0] && f.geom[0][1] === f.geom[f.geom.length - 1][1]
    const green = plan.features.filter(f => f.k === 'green').map(f => path(pr(f), true))
    const waterA = plan.features.filter(f => f.k === 'water' && closed(f)).map(f => path(pr(f), true))
    const waterL = plan.features.filter(f => f.k === 'water' && !closed(f)).map(f => path(pr(f), false))
    const roads = plan.features.filter(f => f.k.startsWith('road:'))
      .map(f => ({ d: path(pr(f), false), w: ROAD_W[f.k.slice(5)] ?? 5 }))
      .sort((x, y) => x.w - y.w)
    const blds = plan.features.filter(f => f.k === 'building' && f.id !== targetId).map(f => path(pr(f), true))
    const tf = plan.features.find(f => f.id === targetId)
    return { layers: { green, waterA, waterL, roads, blds }, box: { x: a[0], y: a[1], w: b[0] - a[0], h: b[1] - a[1] }, target: tf ? pr(tf) : null }
  }, [plan, targetId])

  const scale = 100 // м
  const pad = 14
  return (
    <figure className="drawing">
      <svg viewBox={`${box.x} ${box.y} ${box.w} ${box.h}`} role="img" aria-label={`Генплан: ${title}`}>
        <defs>
          <clipPath id="site-clip"><rect x={box.x} y={box.y} width={box.w} height={box.h} /></clipPath>
          <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" fill="#1f2de6" /><line x1="0" y1="0" x2="0" y2="6" stroke="#f4d9cf" strokeWidth="1.6" />
          </pattern>
        </defs>
        <rect x={box.x} y={box.y} width={box.w} height={box.h} fill="#fbfaf8" />
        <g clipPath="url(#site-clip)">
          {layers.green.map((d, i) => <path key={'g' + i} d={d} fill="#e1e7d6" stroke="none" />)}
          {layers.waterA.map((d, i) => <path key={'wa' + i} d={d} fill="#d5e0e6" stroke="#9fb3bf" strokeWidth="0.6" />)}
          {layers.waterL.map((d, i) => <path key={'wl' + i} d={d} fill="none" stroke="#bccdd6" strokeWidth="10" strokeLinecap="round" />)}
          {layers.roads.map((r, i) => <path key={'ro' + i} d={r.d} fill="none" stroke="#cfcac1" strokeWidth={r.w + 1.6} strokeLinecap="round" strokeLinejoin="round" />)}
          {layers.roads.map((r, i) => <path key={'ri' + i} d={r.d} fill="none" stroke="#fbfaf8" strokeWidth={r.w} strokeLinecap="round" strokeLinejoin="round" />)}
          {layers.blds.map((d, i) => <path key={'b' + i} d={d} fill="#dedad2" stroke="#8f8a82" strokeWidth="0.6" />)}
          {target && <path d={path(target, true)} fill="url(#hatch)" stroke="#0b0c0e" strokeWidth="1.6" />}
          <circle cx="0" cy="0" r="3" fill="#0b0c0e" />
        </g>
        {/* рамка, север, масштаб */}
        <rect x={box.x + 0.5} y={box.y + 0.5} width={box.w - 1} height={box.h - 1} fill="none" stroke="#0b0c0e" strokeWidth="1" />
        <g transform={`translate(${box.x + box.w - pad - 14}, ${box.y + pad + 4})`}>
          <path d="M0,22 L7,0 L14,22 L7,17Z" fill="#0b0c0e" />
          <text x="7" y="36" textAnchor="middle" fontSize="11" fontFamily="JetBrains Mono, monospace" fill="#0b0c0e">N</text>
        </g>
        <g transform={`translate(${box.x + pad}, ${box.y + box.h - pad})`} fontFamily="JetBrains Mono, monospace" fontSize="10" fill="#0b0c0e">
          <rect x="0" y="-6" width={scale / 2} height="6" fill="#0b0c0e" />
          <rect x={scale / 2} y="-6" width={scale / 2} height="6" fill="#fbfaf8" stroke="#0b0c0e" strokeWidth="1" />
          <text x="0" y="-10">0</text><text x={scale} y="-10" textAnchor="end">100 м</text>
        </g>
      </svg>
      <figcaption className="drawing-legend">
        <span><i style={{ background: 'repeating-linear-gradient(45deg,#1f2de6 0 3px,#f4d9cf 3px 4px)' }} />объект</span>
        <span><i style={{ background: '#dedad2' }} />застройка</span>
        <span><i style={{ background: '#e1e7d6', borderColor: '#b8c2a6' }} />зелень</span>
        <span><i style={{ background: '#d5e0e6', borderColor: '#9fb3bf' }} />вода</span>
        <span style={{ marginLeft: 'auto' }}>{plan.license} · данные на {plan.retrieved}</span>
      </figcaption>
    </figure>
  )
}

/** Схема пятна застройки: контур объекта с габаритами по осям. */
export function FootprintScheme({ plan, targetId, area, dims }: { plan: Plan; targetId: string; area: number; dims: [number, number] }) {
  const data = useMemo(() => {
    const f = plan.features.find(x => x.id === targetId)
    if (!f) return null
    const p = projector(plan)
    const pts = f.geom.map(p)
    const xs = pts.map(q => q[0]), ys = pts.map(q => q[1])
    return { pts, minX: Math.min(...xs), maxX: Math.max(...xs), minY: Math.min(...ys), maxY: Math.max(...ys) }
  }, [plan, targetId])
  if (!data) return null
  const { pts, minX, maxX, minY, maxY } = data
  const w = maxX - minX, h = maxY - minY
  const m = Math.max(w, h) * 0.22
  const vb = `${minX - m} ${minY - m} ${w + 2 * m} ${h + 2 * m}`
  const fs = Math.max(w, h) / 32
  const off = m * 0.45
  return (
    <figure className="drawing">
      <svg viewBox={vb} role="img" aria-label="Схема пятна застройки">
        <rect x={minX - m} y={minY - m} width={w + 2 * m} height={h + 2 * m} fill="#fbfaf8" />
        <path d={path(pts, true)} fill="#ebe8e2" stroke="#0b0c0e" strokeWidth={fs / 6} />
        <g stroke="#6e6c68" strokeWidth={fs / 14} fill="none">
          <line x1={minX} y1={maxY + off} x2={maxX} y2={maxY + off} />
          <line x1={minX} y1={maxY + off * 0.5} x2={minX} y2={maxY + off * 1.5} /><line x1={maxX} y1={maxY + off * 0.5} x2={maxX} y2={maxY + off * 1.5} />
          <line x1={maxX + off} y1={minY} x2={maxX + off} y2={maxY} />
          <line x1={maxX + off * 0.5} y1={minY} x2={maxX + off * 1.5} y2={minY} /><line x1={maxX + off * 0.5} y1={maxY} x2={maxX + off * 1.5} y2={maxY} />
        </g>
        <g fontFamily="JetBrains Mono, monospace" fontSize={fs} fill="#0b0c0e">
          <text x={(minX + maxX) / 2} y={maxY + off * 2.3} textAnchor="middle">{w.toFixed(1)} м</text>
          <text x={maxX + off * 1.6} y={(minY + maxY) / 2} transform={`rotate(90 ${maxX + off * 1.6} ${(minY + maxY) / 2})`} textAnchor="middle">{h.toFixed(1)} м</text>
          <text x={(minX + maxX) / 2} y={(minY + maxY) / 2} textAnchor="middle">{area.toLocaleString('ru-RU')} м²</text>
        </g>
      </svg>
      <figcaption className="drawing-legend">
        <span>Габариты по осям север–юг / запад–восток. Минимальный описанный прямоугольник: {dims[0]} × {dims[1]} м.</span>
        <span style={{ marginLeft: 'auto' }}>Контур: {plan.license}</span>
      </figcaption>
    </figure>
  )
}
