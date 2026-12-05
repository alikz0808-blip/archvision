import { thumb } from '../thumb'
import { Fragment, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type TimelineItem } from '../api'
import { GROUP_COLOR, GROUP_LABEL } from '../components/kit'

const ERA_LABEL: Record<string, string> = {
  ancient: 'Античность', medieval: 'Средние века', early_modern: 'Новое время', c19: 'XIX век', c20: 'XX век', c21: 'XXI век',
}

export default function Timeline() {
  const [items, setItems] = useState<TimelineItem[]>([])
  const [group, setGroup] = useState<string>('')
  const [desc, setDesc] = useState(false)
  useEffect(() => { api.timeline().then(setItems) }, [])
  const list = useMemo(() => {
    const xs = items.filter(i => !group || i.group === group)
    return desc ? [...xs].reverse() : xs
  }, [items, group, desc])
  const span = items.length ? `${items[0].year} — ${items[items.length - 1].year}` : ''
  return (
    <section className="section">
      <div className="wrap">
        <div className="sec-head">
          <span className="num">Хронология</span>
          <h2>Лента времени</h2>
          <p>{items.length} объектов, {span}. Видно, как менялись материалы: камень и кирпич → сталь в конце XIX века → железобетон в XX.</p>
        </div>
        <div className="toolbar">
          <div className="chips">
            <button className={`chip-btn ${!group ? 'on' : ''}`} onClick={() => setGroup('')}>Все</button>
            {Object.entries(GROUP_LABEL).map(([g, l]) => <button key={g} className={`chip-btn ${group === g ? 'on' : ''}`} onClick={() => setGroup(g)}>
              <span className="status-dot" style={{ background: GROUP_COLOR[g] }} />{l}</button>)}
          </div>
          <button className="pill" onClick={() => setDesc(!desc)}>{desc ? 'Сначала старые ↑' : 'Сначала новые ↓'}</button>
        </div>
        <div className="timeline">
          {list.map((it, i) => (
            <Fragment key={it.slug}>
              {(i === 0 || list[i - 1].era !== it.era) && <div className="tl-era">{ERA_LABEL[it.era] ?? it.era}</div>}
              <Link to={`/examples/${it.slug}`} className="tl-item">
                <span className="tl-year">{it.year < 0 ? `${-it.year} до н. э.` : it.year}</span>
                {it.photo ? <img src={thumb(it.photo, 500)} alt="" loading="lazy" /> : <div style={{ width: 120, height: 80, background: 'var(--paper-2)' }} />}
                <div>
                  <h4 style={{ fontSize: 19 }}>{it.name_ru}</h4>
                  <div className="sub">{[it.city, it.country].filter(Boolean).join(', ')} · {it.architects.slice(0, 2).join(', ') || 'архитектор не указан'}</div>
                  {it.group && <span className="chip" style={{ marginTop: 6, borderColor: GROUP_COLOR[it.group], color: GROUP_COLOR[it.group] }}>{GROUP_LABEL[it.group]}</span>}
                </div>
              </Link>
            </Fragment>))}
        </div>
      </div>
    </section>
  )
}
