import { useState } from 'react'
import type { WhatIfT } from '../api'
import { TIER_COLOR } from './ui'

const SYSTEM_RU: Record<string, string> = {
  adobe: 'Саман / глина', masonry_unreinforced: 'Кирпич, камень', precast_panel: 'Сборные панели', rc_frame: 'Ж/б каркас',
  rc_wall: 'Ж/б стены (монолит)', steel_frame: 'Стальной каркас', timber: 'Дерево',
}
const tierOf = (ix: number) => ix < 20 ? 'low' : ix < 40 ? 'moderate' : ix < 60 ? 'elevated' : 'high'

function Bars({ rows, current }: { rows: { label: string; index: number; key: string }[]; current: string | null }) {
  return <div>{rows.map(r => <div key={r.key} className="prob" style={{ gridTemplateColumns: '128px 1fr 40px', fontWeight: r.key === current ? 700 : 400 }}>
    <span>{r.label}{r.key === current ? ' ●' : ''}</span>
    <span className="track"><i style={{ width: `${r.index}%`, background: TIER_COLOR[tierOf(r.index)] }} /></span>
    <span className="mono">{r.index}</span></div>)}</div>
}

const TABS = [['year', 'Год постройки'], ['floors', 'Этажность'], ['system', 'Материал']] as const

const nearest = <T,>(xs: T[], val: number | null, get: (x: T) => number) =>
  val == null ? null : xs.reduce((a, b) => Math.abs(get(b) - val) < Math.abs(get(a) - val) ? b : a)

export default function WhatIf({ w, year, floors }: { w: WhatIfT; year: number | null; floors: number | null }) {
  const [tab, setTab] = useState<'year' | 'floors' | 'system'>('year')
  const fl = w.floors
  const ny = nearest(w.years, year, y => y.year), nf = nearest(fl, floors, f => f.floors)
  return (
    <div className="panel">
      <h3>Что если: как индекс зависит от года, этажности и материала</h3>
      <p className="sub" style={{ marginTop: -8 }}>Тот же участок и та же сейсмичность, меняется один параметр. Чем новее здание — тем ниже индекс (строже нормы), чем выше — тем выше индекс, а материал задаёт исходную уязвимость. ● — ближайшее к этому зданию. Переключайте вкладки.</p>
      <div className="wi-tabs" role="tablist">
        {TABS.map(([k, label]) => <button key={k} type="button" role="tab" aria-selected={tab === k}
          className={`pill ${tab === k ? 'on' : ''}`} onClick={() => setTab(k)}>{label}</button>)}
      </div>
      {tab === 'year' && <Bars current={ny ? String(ny.year) : null} rows={w.years.map(y => ({ key: String(y.year), label: `${y.year} г.`, index: y.index }))} />}
      {tab === 'floors' && <Bars current={nf ? String(nf.floors) : null} rows={fl.map(f => ({ key: String(f.floors), label: `${f.floors} эт.`, index: f.index }))} />}
      {tab === 'system' && <Bars current={w.system} rows={w.systems.map(s => ({ key: s.system, label: SYSTEM_RU[s.system] ?? s.system, index: s.index }))} />}
    </div>
  )
}
