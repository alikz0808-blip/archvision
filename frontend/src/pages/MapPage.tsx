import { thumb } from '../thumb'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type MapPoint, type Zone } from '../api'
import { GROUP_COLOR, GROUP_LABEL } from '../components/kit'

export default function MapPage() {
  const el = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const markers = useRef<L.LayerGroup | null>(null)
  const zonesLayer = useRef<L.LayerGroup | null>(null)
  const [points, setPoints] = useState<MapPoint[]>([])
  const [zones, setZones] = useState<Zone[]>([])
  const [groups, setGroups] = useState<Record<string, boolean>>({ masonry: true, concrete: true, steel: true, timber: true, none: true })
  const [showZones, setShowZones] = useState(true)
  const nav = useNavigate()

  useEffect(() => {
    api.map().then(setPoints)
    api.zones().then(setZones)
  }, [])

  useEffect(() => {
    if (!el.current || map.current) return
    map.current = L.map(el.current, { worldCopyJump: true }).setView([35, 30], 2)
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 18, attribution: '© участники <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map.current)
    markers.current = L.layerGroup().addTo(map.current)
    zonesLayer.current = L.layerGroup().addTo(map.current)
    // переход по ссылке из всплывающей карточки без перезагрузки страницы
    map.current.getContainer().addEventListener('click', e => {
      const a = (e.target as HTMLElement).closest('a[data-slug]') as HTMLAnchorElement | null
      if (a) { e.preventDefault(); nav(`/examples/${a.dataset.slug}`) }
    })
    return () => { map.current?.remove(); map.current = null }
  }, [nav])

  useEffect(() => {
    if (!markers.current) return
    markers.current.clearLayers()
    const shown = points.filter(p => groups[p.group ?? 'none'])
    shown.forEach(p => {
      const color = GROUP_COLOR[p.group ?? ''] ?? '#0b0c0e'
      const m = L.circleMarker([p.lat, p.lon], { radius: 8, color: '#0b0c0e', weight: 1.5, fillColor: color, fillOpacity: 0.9 })
      m.bindPopup(`<div style="width:220px;font-family:Inter,sans-serif">
        ${p.photo ? `<img src="${thumb(p.photo, 500)}" style="width:100%;height:120px;object-fit:cover;display:block;margin-bottom:8px" />` : ''}
        <b style="font-size:15px">${p.name_ru}</b><br/><span style="color:#6e6c68;font-size:12px">${p.city ?? ''} · ${p.year ?? '—'} · ${GROUP_LABEL[p.group ?? ''] ?? '—'}</span><br/>
        <a href="/examples/${p.slug}" data-slug="${p.slug}" style="display:inline-block;margin-top:8px;font-size:13px">Открыть разбор →</a></div>`)
      m.bindTooltip(p.name_ru)
      markers.current!.addLayer(m)
    })
    if (shown.length && map.current && !(map.current as unknown as { _fitted?: boolean })._fitted) {
      map.current.fitBounds(L.latLngBounds(shown.map(p => [p.lat, p.lon])), { padding: [40, 40] });
      (map.current as unknown as { _fitted?: boolean })._fitted = true
    }
  }, [points, groups])

  useEffect(() => {
    if (!zonesLayer.current) return
    zonesLayer.current.clearLayers()
    if (!showZones) return
    zones.forEach(z => zonesLayer.current!.addLayer(
      L.circle([z.lat, z.lon], { radius: z.radius_km * 1000, color: '#1f2de6', weight: 1, fillOpacity: 0.12 })
        .bindTooltip(`${z.place}: ${z.intensity} баллов (${z.source_code === 'demo' ? 'демо' : z.source_code})`)))
  }, [zones, showZones])

  const count = (g: string) => points.filter(p => (p.group ?? 'none') === g).length
  return (
    <section style={{ padding: '24px 0 40px' }}>
      <div className="wrap">
        <div className="toolbar">
          <div><span className="eyebrow">Карта</span><h2 style={{ fontSize: 34, marginTop: 6 }}>Объекты на карте мира</h2></div>
          <div className="chips">
            {[...Object.keys(GROUP_LABEL), 'none'].map(g => count(g) > 0 && (
              <button key={g} className={`chip-btn ${groups[g] ? 'on' : ''}`} onClick={() => setGroups({ ...groups, [g]: !groups[g] })}>
                <span className="status-dot" style={{ background: GROUP_COLOR[g] ?? '#0b0c0e' }} />{GROUP_LABEL[g] ?? 'Не указано'} · {count(g)}
              </button>))}
            <button className={`chip-btn ${showZones ? 'on' : ''}`} onClick={() => setShowZones(!showZones)}>Сейсмозоны · {zones.length}</button>
          </div>
        </div>
        <div ref={el} className="map-wrap" />
        <p className="sub" style={{ marginTop: 10 }}>Цвет точки — группа несущей системы. Красные круги — опорные зоны сейсмичности из справочника (редактируются в админке).</p>
      </div>
    </section>
  )
}
