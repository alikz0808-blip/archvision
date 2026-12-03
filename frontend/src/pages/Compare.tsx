import { thumb } from '../thumb'
import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, type CompareItem } from '../api'
import { HBars, useCompare } from '../components/kit'
import { TIER_LABEL } from '../components/ui'

type Row = [string, (c: CompareItem) => string | number | null, ('max' | 'min')?]

const ROWS: Row[] = [
  ['Город', c => [c.city, c.country].filter(Boolean).join(', ')],
  ['Год', c => c.year, 'min'],
  ['Архитекторы', c => c.architects.join(', ') || '—'],
  ['Стили', c => c.styles.join(', ') || '—'],
  ['Несущая система', c => c.structural_label ?? '—'],
  ['Материалы', c => c.materials.join(', ') || '—'],
  ['Высота, м', c => c.height_m, 'max'],
  ['Этажность', c => c.floors, 'max'],
  ['Пятно застройки, м²', c => c.footprint?.area_m2 ?? null, 'max'],
  ['Класс уязвимости EMS-98', c => c.vulnerability_class ?? '—'],
  ['Класс скрининга', c => TIER_LABEL[c.risk_tier] ?? c.risk_tier],
  ['Достоверность разбора', c => c.overall_confidence, 'max'],
  ['Факты / утверждения', c => `${c.facts} / ${c.claims_total}`],
]

export default function Compare() {
  const [params] = useSearchParams()
  const cmp = useCompare()
  const slugs = (params.get('slugs') ?? cmp.slugs.join(',')).split(',').filter(Boolean)
  const [items, setItems] = useState<CompareItem[]>([])
  const [error, setError] = useState('')
  useEffect(() => {
    if (slugs.length) api.compare(slugs).then(setItems).catch(e => setError(e.message)); else setItems([])
  }, [slugs.join(',')]) // eslint-disable-line react-hooks/exhaustive-deps

  const best = (r: Row, c: CompareItem) => {
    if (!r[2]) return false
    const vals = items.map(i => r[1](i)).filter((v): v is number => typeof v === 'number')
    const v = r[1](c)
    return typeof v === 'number' && vals.length > 1 && v === (r[2] === 'max' ? Math.max(...vals) : Math.min(...vals))
  }
  return (
    <section className="section">
      <div className="wrap">
        <div className="sec-head">
          <span className="num">Сравнение</span>
          <h2>Матрица аналогов</h2>
          <p>Выберите до 4 объектов кнопкой «+ Сравнить» в каталоге или на странице объекта. Лучшие значения по числовым признакам подсвечены.</p>
        </div>
        {error && <div className="form-error">{error}</div>}
        {!slugs.length && <p className="sub">Пока ничего не выбрано. <Link to="/examples">Перейти в каталог →</Link></p>}
        {items.length > 0 && <>
          <div style={{ overflowX: 'auto' }}>
            <table className="cmp-table">
              <thead><tr><th />{items.map(c => <td key={c.slug}>
                {c.photo && <img src={thumb(c.photo.url, 500)} alt="" style={{ width: '100%', maxWidth: 240, aspectRatio: '4/3', objectFit: 'cover' }} />}
                <Link to={`/examples/${c.slug}`}><h3 style={{ fontSize: 19, margin: '8px 0 6px' }}>{c.name_ru}</h3></Link>
                <button className="pill" onClick={() => cmp.has(c.slug) && cmp.toggle(c.slug)}>Убрать</button>
              </td>)}</tr></thead>
              <tbody>{ROWS.map(r => <tr key={r[0]}><th>{r[0]}</th>{items.map(c => {
                const v = r[1](c)
                return <td key={c.slug} className={best(r, c) ? 'best' : ''}>{v === null || v === '' ? '—' : typeof v === 'number' ? (Number.isInteger(v) ? v.toLocaleString('ru-RU') : v.toFixed(2)) : v}</td>
              })}</tr>)}</tbody>
            </table>
          </div>
          <div className="grid-3" style={{ marginTop: 40 }}>
            <div className="panel"><h3>Высота, м</h3><HBars data={items.map(c => [c.name_ru, c.height_m ?? 0])} /></div>
            <div className="panel"><h3>Пятно застройки, м²</h3><HBars data={items.map(c => [c.name_ru, c.footprint?.area_m2 ?? 0])} /></div>
            <div className="panel"><h3>Достоверность разбора</h3><HBars data={items.map(c => [c.name_ru, c.overall_confidence])} max={1} /></div>
          </div>
        </>}
      </div>
    </section>
  )
}
