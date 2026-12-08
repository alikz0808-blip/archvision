import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, type Assessment, type RecentAssessment } from '../api'
import { GROUP_COLOR, GROUP_LABEL, useToast } from '../components/kit'
import { ALGO_SHORT } from '../components/ModelCompare'
import { TIER_COLOR } from '../components/ui'
import PhotoMaterial from '../components/PhotoMaterial'
import WhatIf from '../components/WhatIf'

const SYSTEM_SHORT: Record<string, string> = { masonry_unreinforced: 'кладка', rc_frame: 'железобетон', steel_frame: 'сталь', timber: 'дерево' }

const IMPACT: Record<string, [string, string, string]> = {
  raises: ['↑', 'var(--bad)', 'повышает риск'], lowers: ['↓', 'var(--ok)', 'снижает риск'],
  neutral: ['=', 'var(--muted)', 'нейтрально'], unknown: ['?', 'var(--warn)', 'нет данных'],
}

/* ---------- карта: Google Maps (если есть ключ) или Leaflet со спутником Esri ---------- */
interface MapApi { setTarget: (footprint: [number, number][] | null, center?: { lat: number; lon: number }) => void; flyTo: (lat: number, lon: number, z?: number) => void }

type GMaps = { maps: { Map: new (el: HTMLElement, o: object) => GMap; Polygon: new (o: object) => { setMap: (m: unknown) => void }; Marker: new (o: object) => { setMap: (m: unknown) => void } } }
type GMap = { addListener: (ev: string, fn: (e: { latLng: { lat: () => number; lng: () => number } }) => void) => void; panTo: (p: object) => void; setZoom: (z: number) => void }

function loadGoogle(key: string): Promise<GMaps> {
  const w = window as unknown as { google?: GMaps; __gmapsP?: Promise<GMaps> }
  if (w.google?.maps) return Promise.resolve(w.google)
  if (!w.__gmapsP) {
    w.__gmapsP = new Promise((res, rej) => {
      const s = document.createElement('script')
      s.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(key)}&v=weekly&language=ru`
      s.async = true
      s.onload = () => (w.google ? res(w.google) : rej(new Error('Google Maps не загрузился')))
      s.onerror = () => rej(new Error('Google Maps не загрузился'))
      document.head.appendChild(s)
    })
  }
  return w.__gmapsP
}

function MapBox({ onPick, apiRef, googleKey }: { onPick: (lat: number, lon: number) => void; apiRef: React.MutableRefObject<MapApi | null>; googleKey: string | null | undefined }) {
  const el = useRef<HTMLDivElement>(null)
  const [provider, setProvider] = useState<'google' | 'esri' | null>(null)
  useEffect(() => {
    if (!el.current || googleKey === undefined) return
    let cleanup = () => {}
    const start = [43.2389, 76.9455] as const
    const useLeaflet = () => {
      const map = L.map(el.current!, { zoomControl: true }).setView(start as unknown as L.LatLngExpression, 16)
      const sat = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
        { maxZoom: 19, attribution: 'Снимки © Esri, Maxar, Earthstar Geographics' }).addTo(map)
      const labels = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}', { maxZoom: 19 }).addTo(map)
      const osm = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '© участники OpenStreetMap' })
      L.control.layers({ 'Спутник': sat, 'Схема OSM': osm }, { 'Подписи': labels }).addTo(map)
      let poly: L.Polygon | null = null
      map.on('click', e => onPick(e.latlng.lat, e.latlng.lng))
      apiRef.current = {
        setTarget: fp => { poly?.remove(); poly = fp ? L.polygon(fp, { color: '#1f2de6', weight: 3, fillOpacity: 0.25 }).addTo(map) : null },
        flyTo: (la, lo, z = 18) => map.flyTo([la, lo], z),
      }
      setProvider('esri')
      cleanup = () => map.remove()
    }
    if (googleKey) {
      loadGoogle(googleKey).then(g => {
        const map = new g.maps.Map(el.current!, { center: { lat: start[0], lng: start[1] }, zoom: 17, mapTypeId: 'hybrid', tilt: 0, clickableIcons: false })
        let poly: { setMap: (m: unknown) => void } | null = null
        map.addListener('click', e => onPick(e.latLng.lat(), e.latLng.lng()))
        apiRef.current = {
          setTarget: fp => { poly?.setMap(null); poly = fp ? new g.maps.Polygon({ paths: fp.map(([la, lo]) => ({ lat: la, lng: lo })), strokeColor: '#1f2de6', strokeWeight: 3, fillColor: '#1f2de6', fillOpacity: 0.25, map }) : null },
          flyTo: (la, lo, z = 18) => { map.panTo({ lat: la, lng: lo }); map.setZoom(z) },
        }
        setProvider('google')
      }).catch(useLeaflet)
    } else useLeaflet()
    return () => cleanup()
  }, [googleKey]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div style={{ position: 'relative' }}>
      <div ref={el} className="map-wrap" style={{ height: 'calc(100vh - 64px - 150px)', cursor: 'crosshair' }} />
      {provider && <span className="mono map-provider">{provider === 'google' ? 'Google Maps' : 'Спутник Esri · ключ Google не задан'}</span>}
    </div>
  )
}

/* ---------- страница ---------- */
export default function AssessPage() {
  const [params, setParams] = useSearchParams()
  const [googleKey, setGoogleKey] = useState<string | null | undefined>(undefined)
  const [res, setRes] = useState<Assessment | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [q, setQ] = useState('')
  const [recent, setRecent] = useState<RecentAssessment[]>([])
  const [showEv, setShowEv] = useState(false)
  const mapApi = useRef<MapApi | null>(null)
  const toast = useToast()

  useEffect(() => { api.mapsConfig().then(c => setGoogleKey(c.google_maps_key)).catch(() => setGoogleKey(null)); api.recentAssessments().then(setRecent) }, [])

  const [point, setPoint] = useState<[number, number] | null>(null)
  const [ov, setOv] = useState({ levels: '', year: '', material: '' })
  const pick = async (lat: number, lon: number, overrides?: Record<string, unknown>) => {
    setBusy(true); setErr('')
    if (!overrides) setOv({ levels: '', year: '', material: '' })
    setPoint([lat, lon])
    try {
      const r = await api.assess(lat, lon, overrides)
      setRes(r); mapApi.current?.setTarget(r.footprint)
      setParams({ lat: lat.toFixed(6), lon: lon.toFixed(6) }, { replace: true })
      api.recentAssessments().then(setRecent)
    } catch (e) { setErr((e as Error).message); mapApi.current?.setTarget(null) } finally { setBusy(false) }
  }
  // открыть по ссылке ?lat=&lon=
  useEffect(() => {
    const la = Number(params.get('lat')), lo = Number(params.get('lon'))
    if (googleKey !== undefined && la && lo) {
      const t = setTimeout(() => { mapApi.current?.flyTo(la, lo); pick(la, lo) }, 400)
      return () => clearTimeout(t)
    }
  }, [googleKey]) // eslint-disable-line react-hooks/exhaustive-deps

  const search = async (e: FormEvent) => {
    e.preventDefault()
    if (!q.trim()) return
    try {
      // без города Nominatim ищет по всему миру: «Абая 10» находил не Алматы (КТ4). Ищем в Казахстане, по умолчанию — в Алматы
      const query = /алмат|almat|астан|astan|шымкент|караганд|г\.|город|қала/i.test(q) ? q : `${q}, Алматы`
      const r = await fetch(`https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&accept-language=ru&countrycodes=kz&q=${encodeURIComponent(query)}`)
      const j = await r.json()
      if (!j[0]) { toast('Адрес не найден. Попробуйте «улица, дом» — например «Абая 10» — или просто нажмите на здание на карте'); return }
      mapApi.current?.flyTo(Number(j[0].lat), Number(j[0].lon))
      pick(Number(j[0].lat), Number(j[0].lon))
    } catch { toast('Поиск адреса недоступен') }
  }

  const r = res?.risk
  return (
    <section style={{ padding: '20px 0 48px' }}>
      <div className="wrap">
        <div className="toolbar">
          <div><span className="eyebrow">Оценка здания</span><h2 style={{ fontSize: 32, marginTop: 6 }}>Нажмите на любое здание на карте</h2></div>
          <form className="form" onSubmit={search} style={{ display: 'flex', gap: 8 }}>
            <input value={q} onChange={e => setQ(e.target.value)} placeholder="Адрес: Абая 10 или ул. Жандосова 55" style={{ width: 320 }} />
            <button className="btn" type="submit" style={{ height: 44 }}>Найти</button>
          </form>
        </div>
        <div className="assess-layout">
          <MapBox onPick={pick} apiRef={mapApi} googleKey={googleKey} />
          <aside className="assess-panel">
            {busy && <div className="panel"><span className="mono">ИИ анализирует здание: контур OSM, соседи, модель, сейсмика…</span></div>}
            {err && !busy && <div className="form-error">{err}</div>}
            {!res && !busy && !err && <div className="panel">
              <h3>Как это работает</h3>
              <p className="sub">Система находит контур здания в OpenStreetMap, оценивает его по 9 критериям, предсказывает тип конструкции своей ML-моделью и считает предварительный класс сейсмического риска.</p>
              {recent.length > 0 && <><span className="eyebrow" style={{ margin: '14px 0 8px' }}>Недавно проверяли</span>
                {recent.map(x => <button key={x.id} className="recent-btn" onClick={() => { mapApi.current?.flyTo(x.lat, x.lon); pick(x.lat, x.lon) }}>
                  <span className="status-dot" style={{ background: TIER_COLOR[x.tier] }} />{x.name || x.address || x.osm_id}<span className="mono">{x.risk_index ?? '—'}</span></button>)}</>}
            </div>}
            {res && r && !busy && <>
              <div className="panel">
                <span className="eyebrow">{res.osm_id} · {res.area_m2.toLocaleString('ru-RU')} м²</span>
                <h3 style={{ fontSize: 22, margin: '6px 0 4px' }}>{res.name || 'Здание без названия'}</h3>
                <p className="sub" style={{ margin: 0 }}>{res.address || `${res.center.lat}, ${res.center.lon}`}</p>
                <div className="risk-head">
                  <div className="risk-gauge" style={{ ['--v' as string]: r.index ?? 0, ['--c' as string]: TIER_COLOR[r.tier] }}><span>{r.index ?? '—'}</span></div>
                  <div><span className="eyebrow">Класс скрининга</span>
                    <b style={{ fontFamily: 'var(--head)', fontSize: 26, color: TIER_COLOR[r.tier] }}>{r.tier_label}</b>
                    <div className="sub">Уязвимость EMS-98: <b>{r.vulnerability_class ?? '—'}</b> · достоверность {r.confidence.toFixed(2)}</div></div>
                </div>
                {/* пояснение шкалы: в КТ4 смысл оценки поняли не все */}
                <p className="sub score-help">Число в круге — индекс риска от 0 до 100: ожидаемая степень повреждения при расчётном землетрясении
                  {r.hazard?.mean_damage != null && <> (<b>{r.hazard.mean_damage.toFixed(1)} из 5</b> по EMS-98)</>}. Считается макросейсмическим методом: материал и тип конструкции задают исходную уязвимость V,
                  а год (чем новее — тем ниже), этажность (чем выше — тем выше), форма плана и соседи её сдвигают: V{r.hazard?.v != null && <> = <b>{r.hazard.v.toFixed(2)}</b></>}.
                  0–19 — низкий, 20–39 — умеренный, 40–59 — повышенный, 60–100 — высокий. Достоверность (0–1) — насколько уверены данные.</p>
                {r.mixture && <p className="sub score-help">Материал стен неизвестен, поэтому индекс усреднён по вероятностям ИИ:{' '}
                  {Object.entries(r.mixture).sort((a, b) => b[1] - a[1]).map(([s, p]) => `${SYSTEM_SHORT[s] ?? s} ${Math.round(p * 100)}%`).join(', ')}.
                  Укажите материал ниже или загрузите фото фасада — оценка станет точнее.</p>}
              </div>
              <div className="panel">
                <h3>Критерии</h3>
                {res.criteria.map(c => { const [ic, col, txt] = IMPACT[c.impact]; return (
                  <div key={c.key} className="crit" title={txt}>
                    <span className="crit-ic" style={{ color: col, borderColor: col }}>{ic}</span>
                    <div><div className="crit-h"><b>{c.title}</b><span>{c.value}</span></div>
                      <div className="sub">{c.explanation}</div>
                      <div className="mono crit-src">{c.source} · достоверность {c.confidence.toFixed(2)}</div></div>
                  </div>) })}
              </div>
              {res.risk.what_if && <WhatIf w={res.risk.what_if} year={res.year} floors={res.levels} />}
              <form className="panel form" onSubmit={e => { e.preventDefault(); if (point) pick(point[0], point[1], {
                levels: ov.levels ? Number(ov.levels) : null, year: ov.year ? Number(ov.year) : null, material: ov.material || null }) }}>
                <h3>Уточнить данные</h3>
                <p className="sub" style={{ margin: 0 }}>Знаете о здании больше, чем OpenStreetMap? Укажите — ИИ пересчитает оценку. Ваши данные будут помечены как «указано пользователем».</p>
                <div className="form-grid">
                  <label>Этажей<input type="number" min={1} max={200} value={ov.levels} placeholder={res.levels ? String(res.levels) : '—'} onChange={e => setOv({ ...ov, levels: e.target.value })} /></label>
                  <label>Год постройки<input type="number" min={1000} max={2100} value={ov.year} placeholder={res.year ? String(res.year) : '—'} onChange={e => setOv({ ...ov, year: e.target.value })} /></label>
                  <label className="full">Материал стен<select value={ov.material} onChange={e => setOv({ ...ov, material: e.target.value })}>
                    <option value="">не знаю</option><option value="panel">Сборные ж/б панели</option><option value="reinforced_concrete">Монолитный железобетон</option>
                    <option value="brick">Кирпич</option><option value="stone">Камень</option><option value="wood">Дерево</option><option value="steel">Металл</option><option value="adobe">Саман / глина</option></select></label>
                </div>
                <button className="btn" type="submit" disabled={!ov.levels && !ov.year && !ov.material}>Пересчитать оценку</button>
              </form>
              <PhotoMaterial onPick={code => { const next = { ...ov, material: code }; setOv(next); if (point) pick(point[0], point[1], {
                levels: next.levels ? Number(next.levels) : null, year: next.year ? Number(next.year) : null, material: code }) }} />
              {res.ml && <div className="panel">
                <h3>Что думает ИИ о конструкции</h3>
                {Object.entries(res.ml.probabilities).sort((a, b) => b[1] - a[1]).map(([g, p]) =>
                  <div key={g} className="prob"><span>{GROUP_LABEL[g]}</span><span className="track"><i style={{ width: `${p * 100}%`, background: GROUP_COLOR[g] }} /></span><span className="mono">{Math.round(p * 100)}%</span></div>)}
                <p className="sub">Голоса: {(['knn_group', 'tree_group', 'mlp_group'] as const).filter(k => res.ml![k]).map(k => `${ALGO_SHORT[k.replace('_group', '')]} — ${GROUP_LABEL[res.ml![k]!]}`).join(' · ')}</p>
                {res.ml.domain_note && <p className="sub">⚠ {res.ml.domain_note}</p>}
                {res.similar.length > 0 && <p className="sub">Похоже на: {res.similar.map((s, i) => <span key={s.slug}>{i ? ', ' : ''}<Link to={`/examples/${s.slug}`}>{s.name_ru ?? s.slug}</Link></span>)}</p>}
              </div>}
              <div className="panel">
                <button className="pill" onClick={() => setShowEv(!showEv)}>{showEv ? 'Скрыть доказательства' : `Доказательства (${res.claims.length} утверждений)`}</button>
                {showEv && <table className="data" style={{ marginTop: 12 }}><tbody>{res.claims.map(c => <tr key={c.attribute}><td>{c.label}</td><td><b>{c.value_label}</b></td>
                  <td className="mono">{c.confidence.toFixed(2)}</td><td className="sub">{[...new Set(c.evidence.map(e => e.source_title))].join(', ')}</td></tr>)}</tbody></table>}
                <div className="row-actions" style={{ marginTop: 12 }}>
                  <button className="pill" onClick={() => { navigator.clipboard?.writeText(location.href); toast('Ссылка на оценку скопирована') }}>Поделиться</button>
                  <a className="pill" href={`https://www.openstreetmap.org/${res.osm_id.startsWith('w') ? 'way' : 'relation'}/${res.osm_id.slice(1).split('_')[0]}`} target="_blank" rel="noreferrer">Открыть в OSM ↗</a>
                </div>
                <p className="sub" style={{ marginTop: 10 }}>Предварительный скрининг для расстановки приоритетов, а не заключение инженерного обследования.</p>
              </div>
            </>}
          </aside>
        </div>
      </div>
    </section>
  )
}
