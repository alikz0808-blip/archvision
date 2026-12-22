import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, type AtlasCell, type AtlasSummary } from '../api'
import { GROUP_COLOR, GROUP_LABEL } from '../components/kit'
import { TIER_COLOR, TIER_LABEL } from '../components/ui'

type Metric = 'ix' | 'high' | 'res'
const METRIC_LABEL: Record<Metric, string> = { ix: 'Средний индекс риска', high: 'Доля зданий повышенного и высокого риска', res: 'Жители (оценка)' }

function ramp(v: number): string { // 0..1 → светло-жёлтый → терракота → тёмно-красный
  const stops = [[244, 232, 196], [226, 160, 90], [179, 64, 28], [110, 25, 15]]
  const x = Math.min(0.999, Math.max(0, v)) * (stops.length - 1)
  const i = Math.floor(x), f = x - i
  const c = stops[i].map((s, k) => Math.round(s + (stops[i + 1][k] - s) * f))
  return `rgb(${c.join(',')})`
}

export default function AtlasPage() {
  const el = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const gridLayer = useRef<L.LayerGroup | null>(null)
  const bLayer = useRef<L.LayerGroup | null>(null)
  const dLayer = useRef<L.LayerGroup | null>(null)
  const [sum, setSum] = useState<AtlasSummary | null>(null)
  const [cells, setCells] = useState<AtlasCell[]>([])
  const [shapes, setShapes] = useState<Record<string, number[][][]> | null>(null)
  const [metric, setMetric] = useState<Metric>('ix')
  const [zoom, setZoom] = useState(12)
  const [shown, setShown] = useState<{ total: number; shown: number } | null>(null)
  const [err, setErr] = useState('')
  const nav = useNavigate()

  useEffect(() => {
    api.atlasSummary().then(setSum).catch(e => setErr(e.message))
    api.atlasGrid().then(setCells).catch(() => {})
    api.atlasDistricts().then(setShapes).catch(() => {})
  }, [])

  useEffect(() => {
    if (!el.current || map.current) return
    const m = L.map(el.current, { preferCanvas: true }).setView([43.25, 76.93], 12)
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, attribution: '© участники OpenStreetMap', className: 'atlas-tiles',
    }).addTo(m)
    gridLayer.current = L.layerGroup().addTo(m)
    dLayer.current = L.layerGroup().addTo(m)
    bLayer.current = L.layerGroup().addTo(m)
    m.on('zoomend moveend', () => setZoom(m.getZoom()))
    m.getContainer().addEventListener('click', e => {
      const a = (e.target as HTMLElement).closest('a[data-go]') as HTMLAnchorElement | null
      if (a) { e.preventDefault(); nav(a.dataset.go!) }
    })
    map.current = m
    return () => { m.remove(); map.current = null }
  }, [nav])

  // тепловая сетка
  useEffect(() => {
    const g = gridLayer.current, m = map.current
    if (!g || !m) return
    g.clearLayers()
    if (zoom >= 15 || !cells.length) return
    const raw = cells.map(c => metric === 'ix' ? c.ix : metric === 'high' ? c.risk : Math.sqrt(c.res))
    const sorted = [...raw].sort((x, y) => x - y)
    const lo = sorted[Math.floor(sorted.length * 0.05)], hi = sorted[Math.floor(sorted.length * 0.95)]
    const half = 300 / 110_540, halfLon = 300 / (111_320 * Math.cos(43.25 * Math.PI / 180))
    cells.forEach((c, k) => {
      const v = (raw[k] - lo) / (hi - lo || 1)
      L.rectangle([[c.lat - half, c.lon - halfLon], [c.lat + half, c.lon + halfLon]],
        { stroke: false, fillColor: ramp(v), fillOpacity: 0.62 })
        .bindTooltip(`${c.n} зданий · индекс ${c.ix} · повышенный и высокий риск ${Math.round(c.risk * 100)}% · жителей ≈ ${c.res.toLocaleString('ru-RU')}`)
        .addTo(g)
    })
  }, [cells, metric, zoom])

  // границы районов
  useEffect(() => {
    const d = dLayer.current
    if (!d || !shapes || !sum) return
    d.clearLayers()
    Object.entries(shapes).forEach(([name, rings]) => {
      const s = sum.districts.find(x => x.name === name)
      rings.forEach(r => L.polygon(r as L.LatLngExpression[], { color: '#0b0c0e', weight: 1.4, fill: false, dashArray: '4 4' })
        .bindTooltip(`${name}${s ? ` · индекс ${s.avg_index} · повышенный и высокий риск ${Math.round(s.risk_share * 100)}%` : ''}`, { sticky: true }).addTo(d))
    })
  }, [shapes, sum])

  // здания при приближении
  useEffect(() => {
    const b = bLayer.current, m = map.current
    if (!b || !m) return
    b.clearLayers(); setShown(null)
    if (zoom < 15) return
    const bb = m.getBounds()
    let alive = true
    api.atlasBuildings(bb.getSouth(), bb.getWest(), bb.getNorth(), bb.getEast()).then(r => {
      if (!alive) return
      setShown({ total: r.total, shown: r.shown })
      r.items.forEach(x => {
        const tier = ['low', 'moderate', 'elevated', 'high'][x.t]
        L.circleMarker([x.lat, x.lon], { radius: zoom >= 17 ? 6 : 4, weight: 0.8, color: '#0b0c0e', fillColor: TIER_COLOR[tier], fillOpacity: 0.9 })
          .bindPopup(`<div style="font-family:Inter,sans-serif;min-width:200px"><b>${TIER_LABEL[tier]} · индекс ${x.ix}</b><br/>
            <span style="color:#6e6c68;font-size:12px">${x.lv ? (x.lf ? `≈${x.lv} эт. (оценка ИИ)` : `${x.lv} эт.`) : 'этажность не указана'} · ИИ: ${GROUP_LABEL[x.g]} (${x.gp}%) · EMS-98 ${x.vc}${x.pd ? ' · примыкает к соседу' : ''}</span><br/>
            <a href="/assess?lat=${x.lat}&lon=${x.lon}" data-go="/assess?lat=${x.lat}&lon=${x.lon}" style="display:inline-block;margin-top:6px">Подробная оценка по 9 критериям →</a></div>`)
          .addTo(b)
      })
    }).catch(() => {})
    return () => { alive = false }
  }, [zoom, cells]) // eslint-disable-line react-hooks/exhaustive-deps

  if (err) return <section className="section"><div className="wrap"><div className="form-error">{err}</div></div></section>
  const c = sum?.city
  return (
    <>
      <section style={{ padding: '24px 0 16px' }}>
        <div className="wrap">
          <div className="toolbar">
            <div><span className="eyebrow">Атлас · {sum?.meta.city} · данные на {sum?.meta.built}</span>
              <h2 style={{ fontSize: 34, marginTop: 6 }}>Сейсмический атлас города</h2></div>
            <div className="chips">{(Object.keys(METRIC_LABEL) as Metric[]).map(k =>
              <button key={k} className={`chip-btn ${metric === k ? 'on' : ''}`} onClick={() => setMetric(k)}>{METRIC_LABEL[k]}</button>)}</div>
          </div>
          {c && <div className="kpis" style={{ marginBottom: 16 }}>
            <div className="kpi"><b>{c.buildings.toLocaleString('ru-RU')}</b><span className="label">зданий оценено ИИ</span></div>
            <div className="kpi"><b>{Math.round(c.risk_share * 100)}%</b><span className="label">повышенного и высокого риска (индекс ≥ 40); высокого (≥ 60) — {c.tiers.high.toLocaleString('ru-RU')} зд.</span></div>
            <div className="kpi"><b>≈ {Math.round(c.residents_risk / 1000).toLocaleString('ru-RU')} тыс.</b><span className="label">жителей в зданиях повышенного и высокого риска (оценка){sum.meta.population ? ` — из ${(c.residents / 1e6).toFixed(2).replace('.', ',')} млн жителей города` : ''}</span></div>
            <div className="kpi"><b>{Math.round(c.with_levels * 100)}%</b><span className="label">зданий с этажностью в OSM{c.levels_ai ? `, у ${Math.round(c.levels_ai * 100)}% её оценила модель` : ''}</span></div>
          </div>}
          <div style={{ position: 'relative' }}>
            <div ref={el} className="map-wrap" style={{ height: '68vh' }} />
            <div className="atlas-legend">
              {zoom < 15 ? <><b>{METRIC_LABEL[metric]}</b><span className="atlas-ramp" /><span className="mono">ниже — выше по городу · ячейка 600 м</span>
                <span className="sub">Приблизьте карту, чтобы увидеть отдельные здания</span></>
                : <><b>Класс скрининга</b>{(['low', 'moderate', 'elevated', 'high'] as const).map(t =>
                  <span key={t} className="sub"><span className="status-dot" style={{ background: TIER_COLOR[t] }} />{TIER_LABEL[t]}</span>)}
                  {shown && <span className="mono">{shown.shown.toLocaleString('ru-RU')} из {shown.total.toLocaleString('ru-RU')}{shown.total > shown.shown ? ' (самые рискованные)' : ''}</span>}</>}
            </div>
          </div>
        </div>
      </section>

      {sum && <section className="section" style={{ paddingTop: 24 }}>
        <div className="wrap">
          <div className="sec-head"><span className="num">Районы</span><h2>Где обследовать в первую очередь</h2>
            <p>Районы отсортированы по среднему индексу риска. Нажмите на район, чтобы показать его на карте.</p></div>
          <table className="data">
            <thead><tr><th>Район</th><th>Зданий</th><th style={{ width: 220 }}>Средний индекс</th><th>Повышенный и высокий риск</th><th>Жителей в таких зданиях</th><th>Конструкции (ИИ)</th></tr></thead>
            <tbody>{sum.districts.map(d => (
              <tr key={d.name} className="clickable" onClick={() => {
                const rs = shapes?.[d.name]; if (rs && map.current) map.current.fitBounds(L.latLngBounds(rs.flat() as L.LatLngExpression[]))
                window.scrollTo({ top: 0, behavior: 'smooth' })
              }}>
                <td><b>{d.name}</b></td><td>{d.buildings.toLocaleString('ru-RU')}</td>
                <td><div className="prob" style={{ gridTemplateColumns: '1fr 40px', margin: 0 }}><span className="track"><i style={{ width: `${d.avg_index}%`, background: ramp((d.avg_index - 30) / 60) }} /></span><span className="mono">{d.avg_index}</span></div></td>
                <td>{Math.round(d.risk_share * 100)}%</td>
                <td>≈ {d.residents_risk.toLocaleString('ru-RU')}</td>
                <td><div className="tree-bar" style={{ height: 8, width: 140 }}>{Object.entries(d.groups).filter(([, v]) => v).map(([g, v]) =>
                  <i key={g} title={`${GROUP_LABEL[g]}: ${v}`} style={{ flex: v, background: GROUP_COLOR[g] }} />)}</div></td>
              </tr>))}</tbody>
          </table>

          <div className="grid-2" style={{ marginTop: 32 }}>
            <div className="panel"><h3>Как считается</h3>
              <p className="sub">Для каждого здания из OpenStreetMap: этажность, площадь и форма контура, материал (если указан), примыкание соседей (общие вершины контуров). Тип несущей конструкции предсказывает своя модель ArchVision. Класс уязвимости EMS-98 × сейсмичность площадки ({sum.meta.hazard_intensity} баллов) + модификаторы → индекс 0–100 и класс скрининга.</p>
              <p className="sub">Жители — грубая оценка: площадь × этажность × {sum.meta.assumptions.living_share} / {sum.meta.assumptions.m2_per_person} м² на человека для многоквартирных домов и {sum.meta.assumptions.persons_per_house} человека на частный дом.
                {sum.meta.population && <> У большинства зданий в OpenStreetMap тип не указан: если нет признаков нежилого назначения, здание 60–300 м² считаем частным домом, а крупное от 4 этажей — многоквартирным. Подсчёт даёт ≈ {(sum.meta.population.estimated_raw / 1e6).toFixed(2).replace('.', ',')} млн. Это близко к официальной численности города ({sum.meta.population.source}); небольшая разница выравнивается общим множителем.</>}</p>
              <Link className="arrow-link" to="/assess">Подробная оценка одного здания →</Link></div>
            <div className="panel"><h3>Ограничения — честно</h3>
              <p className="sub">Это предварительный скрининг для расстановки приоритетов, а не заключение о безопасности конкретного дома. Сейсмичность — демо-значение для всего города, без микрорайонирования и грунтов. Этажность указана в OSM только у {Math.round((c?.with_levels ?? 0) * 100)}% зданий — для остальных её оценивает регрессионная модель (ошибка в среднем меньше этажа), год постройки почти не указан в OSM; средняя уверенность модели — {Math.round((c?.avg_model_conf ?? 0) * 100)}%. Точность растёт, когда пользователи уточняют данные на странице оценки.</p>
              <p className="sub">{sum.meta.source}</p></div>
          </div>
        </div>
      </section>}
    </>
  )
}
