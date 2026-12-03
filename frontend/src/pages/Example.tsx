import { Fragment, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, type ShowcaseDetail, type ShowcaseItem, type SitePlan } from '../api'
import Credit from '../components/Credit'
import { FootprintScheme, SitePlanDrawing } from '../components/SitePlan'
import { ConfBar, StatusChip, TIER_COLOR } from '../components/ui'
import { ObjectCards } from './Landing'

const SECTIONS = [['passport', 'Паспорт'], ['site', 'Генплан'], ['plan', 'План / схема'], ['analysis', 'Анализ'], ['seismic', 'Сейсмика'], ['sources', 'Источники']]

export function Examples() {
  const [items, setItems] = useState<ShowcaseItem[]>([])
  useEffect(() => { api.showcase().then(setItems).catch(() => {}) }, [])
  return (
    <section className="section">
      <div className="wrap">
        <div className="sec-head">
          <span className="num">Каталог</span>
          <h2>Разобранные объекты</h2>
          <p>Нажмите на объект, чтобы увидеть паспорт, генплан, план, утверждения с источниками и сейсмический скрининг.</p>
        </div>
        <ObjectCards items={items} />
      </div>
    </section>
  )
}

export default function Example() {
  const { slug = '' } = useParams()
  const [a, setA] = useState<ShowcaseDetail | null>(null)
  const [site, setSite] = useState<SitePlan | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    setA(null); setSite(null); window.scrollTo(0, 0)
    api.example(slug).then(setA).catch(e => setError(e.message))
    api.site(slug).then(setSite).catch(() => {})
  }, [slug])

  if (error) return <div className="wrap" style={{ padding: 48 }}><div className="form-error">{error}</div><Link to="/examples">← Каталог</Link></div>
  if (!a) return <div className="wrap" style={{ padding: 48 }}><span className="mono">Загрузка…</span></div>

  const c = (attr: string) => a.claims.find(x => x.attribute === attr)
  const facts = a.claims.filter(x => x.status === 'fact' || x.status === 'verified').length
  const r = a.risk
  const H = [6, 7, 8, 9, 10], V = ['A', 'B', 'C', 'D', 'E']
  const vi: Record<string, number> = { A: 4, B: 3, C: 2, D: 1, E: 0 }
  const tierOf = (h: number, v: string) => { const s = h - 5 + vi[v]; return s <= 2 ? 'low' : s <= 4 ? 'moderate' : s <= 6 ? 'elevated' : 'high' }

  return (
    <>
      <section className="obj-hero">
        <figure className="hero-photo">
          <img src={a.photos[0].url} alt={a.name_ru} />
          <figcaption className="cap"><span /><Credit p={a.photos[0]} light /></figcaption>
        </figure>
        <div className="obj-title">
          <Link to="/examples" className="mono" style={{ textDecoration: 'none' }}>← Каталог объектов</Link>
          <div>
            <span className="eyebrow">{a.city} · {a.country}</span>
            <h1 style={{ marginTop: 12 }}>{a.name_ru}</h1>
            <p className="where" style={{ marginBottom: 0 }}>{a.name_full_ru !== a.name_ru ? a.name_full_ru + ' · ' : ''}{a.name_en}</p>
          </div>
          <dl className="passport">
            <dt>Архитектор</dt><dd>{a.architects.join(', ') || '—'}</dd>
            <dt>Год</dt><dd>{a.year ?? '—'}</dd>
            <dt>Стиль</dt><dd>{c('style')?.value_label ?? '—'}</dd>
            <dt>Конструкция</dt><dd>{c('structural_system')?.value_label ?? '—'}</dd>
            {c('height_m') && <><dt>Высота</dt><dd>{c('height_m')!.value_label} м</dd></>}
            <dt>Координаты</dt><dd className="mono" style={{ fontSize: 12, textTransform: 'none' }}>{a.coords.lat.toFixed(5)}, {a.coords.lon.toFixed(5)}</dd>
          </dl>
          <div className="stat-row" style={{ gridTemplateColumns: '1fr 1fr 1fr' }}>
            <div><b>{a.overall_confidence.toFixed(2)}</b><span className="label">достоверность</span></div>
            <div><b>{facts}/{a.claims.length}</b><span className="label">фактов</span></div>
            <div><b>{r.vulnerability_class ?? '—'}</b><span className="label">класс EMS-98</span></div>
          </div>
        </div>
      </section>

      <nav className="obj-nav"><div className="wrap">
        {SECTIONS.map(([id, n], i) => <a key={id} href={`#${id}`}>{String(i + 1).padStart(2, '0')} {n}</a>)}
      </div></nav>

      <div className="wrap">
        <section className="obj-sec" id="passport">
          <div className="sec-head"><span className="num">01 / Паспорт</span><h2>Об объекте</h2>
            <p>{a.extract_ru} <a href={a.wiki_ru} target="_blank" rel="noreferrer" className="mono" style={{ fontSize: 11 }}>Википедия ↗</a></p></div>
          <div className="two-1">
            <div style={{ display: 'grid', gap: 20 }}>
              {a.notes.map(n => <p key={n} className="note" style={{ margin: 0 }}>{n}</p>)}
              <span className="sub">Заметки — редакционная справка GASA Vision по открытым источникам.</span>
            </div>
            {a.photos[1] && <figure className="photo-fig"><img src={a.photos[1].url} alt={a.name_ru} style={{ aspectRatio: '4/5', objectFit: 'cover' }} /><figcaption><Credit p={a.photos[1]} /></figcaption></figure>}
          </div>
        </section>

        <section className="obj-sec" id="site">
          <div className="sec-head"><span className="num">02 / Генплан</span><h2>Ситуация и окружение</h2>
            <p>Застройка, улицы, вода и озеленение в радиусе ~250 м по данным OpenStreetMap. Объект заштрихован, точка — координата Wikidata.</p></div>
          {site ? <SitePlanDrawing plan={site} targetId={a.footprint?.id ?? null} title={a.name_ru} /> : <span className="mono">Загрузка генплана…</span>}
          {a.footprint && (
            <div className="stat-row" style={{ marginTop: 24 }}>
              <div><b>{a.footprint.area_m2.toLocaleString('ru-RU')} м²</b><span className="label">пятно застройки</span></div>
              <div><b>{a.footprint.length_m} × {a.footprint.width_m}</b><span className="label">габариты, м</span></div>
              <div><b>{a.footprint.vertices}</b><span className="label">вершин контура</span></div>
              <div><b>{c('plan_shape')?.value_label ?? '—'}</b><span className="label">форма плана (оценка)</span></div>
            </div>)}
        </section>

        <section className="obj-sec" id="plan">
          <div className="sec-head"><span className="num">03 / План</span><h2>{a.plan ? 'План здания' : 'Схема пятна застройки'}</h2>
            <p>{a.plan ? 'Исторический или обмерный план из открытого архива Wikimedia Commons.' : 'Опубликованного плана в открытом доступе нет — схема построена по контуру здания в OpenStreetMap.'}</p></div>
          <div className={a.plan && site && a.footprint ? 'two' : ''}>
            {a.plan && <figure className="plan-img"><img src={a.plan.url} alt={`План: ${a.name_ru}`} /><figcaption><span className="credit">План: {a.plan.author} · {a.plan.license} · <a href={a.plan.page} target="_blank" rel="noreferrer">Wikimedia Commons</a></span></figcaption></figure>}
            {site && a.footprint && <FootprintScheme plan={site} targetId={a.footprint.id} area={a.footprint.area_m2} dims={[a.footprint.length_m, a.footprint.width_m]} />}
          </div>
        </section>

        <section className="obj-sec" id="analysis">
          <div className="sec-head"><span className="num">04 / Анализ</span><h2>Утверждения и доказательства</h2>
            <p>Каждое значение — утверждение. Вес свидетельства w = r (надёжность источника) × p (уверенность модуля). Нажмите на строку, чтобы раскрыть доказательства.</p></div>
          <table className="claims">
            <thead><tr><th>Атрибут</th><th>Значение</th><th style={{ width: 170 }}>Достоверность</th><th>Статус</th><th>Источники</th></tr></thead>
            <tbody>{a.claims.map(cl => (
              <Fragment key={cl.attribute}>
                <tr className="clickable" onClick={() => setOpen(open === cl.attribute ? null : cl.attribute)}>
                  <td className="muted">{cl.label}</td>
                  <td className="val">{cl.value_label}{cl.status === 'conflict' && cl.alternatives.length ? ` · ${cl.alternatives.map(x => x.value_label).join(' · ')}` : ''}</td>
                  <td><ConfBar value={cl.confidence} /></td>
                  <td><StatusChip status={cl.status} /></td>
                  <td><div className="srcs">{[...new Set(cl.evidence.map(e => e.source_title))].map(s => <span key={s} className="chip src">{s}</span>)}</div></td>
                </tr>
                {open === cl.attribute && (
                  <tr className="ev-rows"><td colSpan={5}>
                    <p className="sub" style={{ margin: '0 0 8px' }}>{cl.explanation}</p>
                    {cl.evidence.map((e, i) => (
                      <div key={i} className="match" style={{ gridTemplateColumns: '220px 1fr 160px' }}>
                        <span><b>{e.source_title}</b> <span className="mono">({e.module})</span></span>
                        <span>{e.value_label}<br /><span className="sub">{e.excerpt}</span></span>
                        <span className="mono" style={{ fontSize: 11 }}>r {e.reliability.toFixed(2)} × p {e.module_confidence.toFixed(2)} = <b>{e.weight.toFixed(2)}</b></span>
                      </div>))}
                  </td></tr>)}
              </Fragment>))}
            </tbody>
          </table>
        </section>

        <section className="obj-sec" id="seismic">
          <div className="sec-head"><span className="num">05 / Сейсмика</span><h2>Предварительный скрининг</h2>
            <p>Класс уязвимости по шкале EMS-98 из несущей системы и эпохи, плюс модификаторы. Класс риска выводится, только если известна сейсмичность площадки.</p></div>
          <div className="two">
            <div>
              <div className="matrix">
                <div className="h">V \ баллы</div>{H.map(h => <div key={h} className="h">{h}</div>)}
                {V.map(v => [<div key={v} className="h">{v}</div>, ...H.map(h => {
                  const on = h === r.hazard.intensity && v === r.vulnerability_class
                  const col = v === r.vulnerability_class && !r.hazard.intensity
                  return <div key={v + h} className={`c ${on ? 'on' : ''}`} style={{ background: TIER_COLOR[tierOf(h, v)], opacity: on || col ? 1 : 0.35 }}>{on ? '●' : ''}</div>
                })])}
              </div>
              <p className="sub" style={{ marginTop: 12 }}>{r.hazard.intensity ? `Площадка: ${r.hazard.intensity} баллов (${r.hazard.place}, демо-таблица).` : 'Строка класса уязвимости подсвечена целиком: сейсмичность площадки в справочнике не задана.'}</p>
            </div>
            <div style={{ display: 'grid', gap: 18, alignContent: 'start' }}>
              <div>
                <span className="eyebrow">Класс скрининга</span>
                <div className="tier-big" style={{ color: r.tier === 'insufficient_data' ? 'var(--ink)' : TIER_COLOR[r.tier], marginTop: 8 }}>{r.tier_label}</div>
                <p className="sub">Класс уязвимости: <b>{r.vulnerability_class ?? '—'}</b> · достоверность входа {r.confidence.toFixed(2)}</p>
              </div>
              <div>
                {r.factors.map(f => <div key={f.code} className="factor"><span className="sev" style={{ background: 'var(--accent)' }}>+{f.severity}</span><span>{f.note}</span><span className="chip src">{f.attribute}</span></div>)}
                {r.missing.map(m => <div key={m} className="factor"><span className="sev" style={{ background: 'var(--muted)' }}>?</span><span>{m}</span><span /></div>)}
              </div>
              <div className="disclaimer">Предварительный аналитический скрининг. Не является заключением инженерного обследования или экспертизы проекта. Статус: <b>{r.status}</b>.</div>
            </div>
          </div>
        </section>

        <section className="obj-sec" id="sources" style={{ borderBottom: 0 }}>
          <div className="sec-head"><span className="num">06 / Источники</span><h2>Данные и лицензии</h2><p>Все сведения взяты из открытых источников и сохранены как снимок на дату.</p></div>
          <dl className="passport" style={{ gridTemplateColumns: '200px 1fr' }}>
            <dt>Wikidata</dt><dd><a href={a.sources.wikidata} target="_blank" rel="noreferrer">{a.qid}</a> · CC0</dd>
            <dt>Википедия</dt><dd><a href={a.wiki_ru} target="_blank" rel="noreferrer">статья</a> · CC BY-SA</dd>
            <dt>OpenStreetMap</dt><dd>{a.sources.osm_license}{a.sources.osm_retrieved ? ` · снимок ${a.sources.osm_retrieved}` : ''}</dd>
            {a.photos.map((p, i) => <Fragment key={p.file}><dt>Фото {i + 1}</dt><dd><Credit p={p} /></dd></Fragment>)}
            {a.plan && <><dt>План</dt><dd className="credit">{a.plan.author} · {a.plan.license} · <a href={a.plan.page} target="_blank" rel="noreferrer">Commons</a></dd></>}
            <dt>Справка</dt><dd>Редакционная справка GASA Vision (вес 0.7) — помечена в доказательствах отдельно.</dd>
          </dl>
        </section>
      </div>
    </>
  )
}
