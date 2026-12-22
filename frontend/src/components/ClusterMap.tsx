import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type ClusterResult } from '../api'
import { GROUP_COLOR, GROUP_LABEL } from './kit'

const CLUSTER_COLORS = ['#1f2de6', '#2f5d7c', '#5f7a3f', '#8a6a4f', '#7a4a8c', '#c19a2e', '#3f8a85']

function Curve({ data, k }: { data: ClusterResult['curve']; k: number }) {
  const W = 420, H = 170, P = 30
  const xs = data.map(d => d.k), sil = data.map(d => d.silhouette), pur = data.map(d => d.purity)
  const x = (v: number) => P + ((v - xs[0]) / (xs[xs.length - 1] - xs[0] || 1)) * (W - 2 * P)
  const y = (v: number) => H - P - v * (H - 2 * P)
  const line = (vals: number[]) => data.map((d, i) => `${x(d.k)},${y(vals[i])}`).join(' ')
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Силуэт и чистота по числу кластеров">
      <line x1={P} y1={H - P} x2={W - P} y2={H - P} stroke="#0b0c0e" /><line x1={P} y1={P} x2={P} y2={H - P} stroke="#0b0c0e" />
      <polyline points={line(sil)} fill="none" stroke="#2f5d7c" strokeWidth="2" />
      <polyline points={line(pur)} fill="none" stroke="#1f2de6" strokeWidth="2" strokeDasharray="4 3" />
      {data.map(d => <g key={d.k}>
        <text x={x(d.k)} y={H - P + 14} fontSize="11" textAnchor="middle" fontFamily="JetBrains Mono" fontWeight={d.k === k ? 700 : 400}>{d.k}</text>
        <circle cx={x(d.k)} cy={y(d.silhouette)} r={d.k === k ? 5 : 3} fill="#2f5d7c" />
        <circle cx={x(d.k)} cy={y(d.purity)} r={d.k === k ? 5 : 3} fill="#1f2de6" />
      </g>)}
      <text x={P} y={P - 10} fontSize="11" fontFamily="JetBrains Mono" fill="#2f5d7c">— силуэт</text>
      <text x={P + 90} y={P - 10} fontSize="11" fontFamily="JetBrains Mono" fill="#1f2de6">- - совпадение с типами</text>
    </svg>
  )
}

export default function ClusterMap() {
  const [k, setK] = useState<number | null>(null)
  const [r, setR] = useState<ClusterResult | null>(null)
  const [colorBy, setColorBy] = useState<'cluster' | 'group'>('cluster')
  const [hover, setHover] = useState<ClusterResult['points'][number] | null>(null)
  const [err, setErr] = useState('')
  const nav = useNavigate()
  useEffect(() => { api.clusters(k ?? undefined).then(setR).catch(e => setErr(e.message)) }, [k])
  if (err) return <p className="sub">{err}</p>
  if (!r) return <span className="mono">Считаю кластеры…</span>

  const W = 760, H = 460, P = 30
  const xs = r.points.map(p => p.x), ys = r.points.map(p => p.y)
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  const sx = (v: number) => P + ((v - x0) / (x1 - x0 || 1)) * (W - 2 * P)
  const sy = (v: number) => H - P - ((v - y0) / (y1 - y0 || 1)) * (H - 2 * P)
  const color = (p: ClusterResult['points'][number]) => colorBy === 'cluster' ? CLUSTER_COLORS[p.cluster % 7] : (GROUP_COLOR[p.group ?? ''] ?? '#999')

  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 24 }}>
      <div className="toolbar">
        <div className="chips">
          <span className="lbl-text" style={{ alignSelf: 'center', marginRight: 6 }}>Число кластеров k</span>
          {r.curve.map(c => <button key={c.k} className={`chip-btn ${r.k === c.k ? 'on' : ''}`} onClick={() => setK(c.k)}>{c.k}{c.k === r.best_k ? ' ★' : ''}</button>)}
        </div>
        <div className="chips">
          <button className={`chip-btn ${colorBy === 'cluster' ? 'on' : ''}`} onClick={() => setColorBy('cluster')}>Цвет: найденные кластеры</button>
          <button className={`chip-btn ${colorBy === 'group' ? 'on' : ''}`} onClick={() => setColorBy('group')}>Цвет: настоящий тип конструкции</button>
        </div>
      </div>
      <div className="two-1">
        <div className="panel" style={{ position: 'relative' }}>
          <h3>Карта сходства (PCA): {r.points.length} объектов</h3>
          <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Карта сходства зданий">
            <line x1={P} y1={H - P} x2={W - P} y2={H - P} stroke="#c3beb5" /><line x1={P} y1={P} x2={P} y2={H - P} stroke="#c3beb5" />
            <text x={W - P} y={H - 8} fontSize="11" textAnchor="end" fontFamily="JetBrains Mono" fill="#6e6c68">
              ГК-1 ({Math.round(r.explained[0] * 100)}% разброса): {r.loadings[0].slice(0, 2).map(l => l.label).join(', ')} →</text>
            <text x={12} y={P - 10} fontSize="11" fontFamily="JetBrains Mono" fill="#6e6c68">
              ↑ ГК-2 ({Math.round(r.explained[1] * 100)}%): {r.loadings[1].slice(0, 2).map(l => l.label).join(', ')}</text>
            {r.points.map(p => (
              <circle key={p.slug} cx={sx(p.x)} cy={sy(p.y)} r={hover?.slug === p.slug ? 9 : 6.5} fill={color(p)} stroke="#0b0c0e" strokeWidth="1"
                style={{ cursor: 'pointer' }} onMouseEnter={() => setHover(p)} onMouseLeave={() => setHover(null)} onClick={() => nav(`/examples/${p.slug}`)} />))}
          </svg>
          {hover && <div className="cluster-tip" style={{ left: `${(sx(hover.x) / W) * 100}%`, top: `${(sy(hover.y) / H) * 100}%` }}>
            {hover.photo && <img src={hover.photo.replace(/\/(\d+)px-([^/]+)$/, '/330px-$2')} alt="" />}
            <b>{hover.name}</b><span className="sub">{hover.city} · {hover.year ?? '—'}</span>
            <span className="sub">Кластер {hover.cluster + 1} · {hover.group ? GROUP_LABEL[hover.group] : 'тип не указан'}</span>
          </div>}
          <p className="sub">Каждая точка — здание. Близкие точки похожи по признакам. Нажмите на точку, чтобы открыть объект.</p>
        </div>
        <div style={{ display: 'grid', gap: 16, alignContent: 'start' }}>
          <div className="kpis" style={{ gridTemplateColumns: '1fr 1fr' }}>
            <div className="kpi"><b>{r.silhouette.toFixed(2)}</b><span className="label">силуэт (−1…1)</span></div>
            <div className="kpi"><b>{Math.round(r.purity * 100)}%</b><span className="label">совпадение с типами</span></div>
          </div>
          <div className="panel"><h3>Как выбрать k</h3><Curve data={r.curve} k={r.k} />
            <p className="sub">Силуэт показывает, насколько кластеры отделены друг от друга. ★ — лучший силуэт (k = {r.best_k}).</p></div>
        </div>
      </div>
      <div className="grid-2">
        {r.clusters.map(c => (
          <div key={c.id} className="panel" style={{ borderLeft: `4px solid ${CLUSTER_COLORS[c.id % 7]}` }}>
            <h3>Кластер {c.id + 1} · {c.size} объ.{c.median_year ? ` · медиана ${c.median_year} г.` : ''}</h3>
            <div className="tree-bar" style={{ height: 10, marginBottom: 8 }}>{Object.entries(c.composition).filter(([, v]) => v).map(([g, v]) =>
              <i key={g} title={`${GROUP_LABEL[g]}: ${v}`} style={{ flex: v, background: GROUP_COLOR[g] }} />)}</div>
            <p className="sub" style={{ margin: '0 0 8px' }}>{Object.entries(c.composition).filter(([, v]) => v).map(([g, v]) => `${GROUP_LABEL[g]} ${v}`).join(' · ')}</p>
            <p style={{ margin: '0 0 6px', fontSize: 13.5 }}>Отличается: {c.traits.map(t => `${t.label} ${t.z > 0 ? '↑' : '↓'}`).join(', ')}</p>
            <p className="sub" style={{ margin: 0 }}>{c.members.join(', ')}{c.size > c.members.length ? '…' : ''}</p>
          </div>))}
      </div>
    </div>
  )
}
