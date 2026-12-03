import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, download, type CatalogResult, type Filters } from '../api'
import { useToast } from '../components/kit'
import { ObjectCards } from './Landing'

const SORTS: [string, string][] = [['name', 'По названию'], ['year', 'Сначала старые'], ['-year', 'Сначала новые'],
  ['-height', 'По высоте'], ['-confidence', 'По достоверности']]

export default function Catalog() {
  const [params, setParams] = useSearchParams()
  const filters: Filters = Object.fromEntries(params.entries())
  const [data, setData] = useState<CatalogResult | null>(null)
  const [q, setQ] = useState(filters.q ?? '')
  const toast = useToast()

  useEffect(() => { api.catalog(filters).then(setData).catch(e => toast(e.message)) }, [params.toString()]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { // поиск с задержкой, чтобы не дёргать API на каждую букву
    const t = setTimeout(() => { if ((filters.q ?? '') !== q) set('q', q) }, 350)
    return () => clearTimeout(t)
  }, [q]) // eslint-disable-line react-hooks/exhaustive-deps

  const set = (k: keyof Filters, v: string | undefined) => {
    const p = new URLSearchParams(params)
    if (v) p.set(k, v); else p.delete(k)
    setParams(p, { replace: true })
  }
  const f = data?.facets
  const active = Object.keys(filters).filter(k => k !== 'sort').length

  return (
    <section className="section">
      <div className="wrap">
        <div className="sec-head">
          <span className="num">Каталог</span>
          <h2>Объекты в базе</h2>
          <p>Поиск по названию, городу, архитектору и стилю. Фильтры по стране, эпохе, конструкции и сейсмической уязвимости. Выборку можно выгрузить в CSV или сравнить.</p>
        </div>
        <div className="layout-filters">
          <aside className="filters form">
            <label>Поиск<input value={q} onChange={e => setQ(e.target.value)} placeholder="Гауди, Алматы, модерн…" /></label>
            <div><span className="lbl-text">Конструкция</span>
              <div className="chips">{f?.structures.map(([k, label, n]) =>
                <button key={k} className={`chip-btn ${filters.structure === k ? 'on' : ''}`} onClick={() => set('structure', filters.structure === k ? undefined : k)}>{label.split(' (')[0]} · {n}</button>)}</div></div>
            <label>Страна<select value={filters.country ?? ''} onChange={e => set('country', e.target.value || undefined)}>
              <option value="">Все страны</option>{f?.countries.map(([c, n]) => <option key={c} value={c}>{c} ({n})</option>)}</select></label>
            <label>Эпоха<select value={filters.era ?? ''} onChange={e => set('era', e.target.value || undefined)}>
              <option value="">Все эпохи</option>{f?.eras.filter(e => e[2]).map(([k, label, n]) => <option key={k} value={k}>{label} ({n})</option>)}</select></label>
            <label>Стиль<select value={filters.style ?? ''} onChange={e => set('style', e.target.value || undefined)}>
              <option value="">Все стили</option>{f?.styles.map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
            <label>Архитектор<select value={filters.architect ?? ''} onChange={e => set('architect', e.target.value || undefined)}>
              <option value="">Все архитекторы</option>{f?.architects.map(([id, name]) => <option key={id} value={id}>{name}</option>)}</select></label>
            <div><span className="lbl-text">Класс уязвимости EMS-98</span>
              <div className="chips">{f?.vclasses.map(([c, n]) =>
                <button key={c} className={`chip-btn ${filters.vclass === c ? 'on' : ''}`} onClick={() => set('vclass', filters.vclass === c ? undefined : c)}>{c} · {n}</button>)}</div></div>
            {active > 0 && <button className="btn ghost" onClick={() => { setQ(''); setParams({}, { replace: true }) }}>Сбросить фильтры ({active})</button>}
          </aside>
          <div>
            <div className="toolbar">
              <span className="mono">Найдено: {data?.count ?? '…'} из {data?.total ?? '…'}</span>
              <div style={{ display: 'flex', gap: 10, alignItems: 'center' }} className="form">
                <select value={filters.sort ?? 'name'} onChange={e => set('sort', e.target.value)} style={{ height: 38 }}>
                  {SORTS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
                <button className="btn ghost" style={{ height: 38 }} onClick={async () => download(await api.csv(filters), 'archvision-catalog.csv')}>Экспорт CSV</button>
              </div>
            </div>
            {data && data.count === 0 && <p className="sub">Ничего не найдено — попробуйте убрать часть фильтров.</p>}
            {data && <ObjectCards items={data.items} />}
          </div>
        </div>
      </div>
    </section>
  )
}
