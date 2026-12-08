import { thumb } from '../thumb'
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, type ShowcaseItem } from '../api'
import Credit from '../components/Credit'
import { CompareButton } from '../components/kit'
import { TIER_LABEL } from '../components/ui'

const STEPS = [
  ['01', 'Фото', 'Загрузите снимок. Из EXIF берутся координаты, дата и направление съёмки.'],
  ['02', 'Распознавание', 'Claude Vision оценивает несущую систему, этажность, форму плана — только то, что видно на фото.'],
  ['03', 'Открытые данные', 'OpenStreetMap даёт контур и окружение, Wikidata — архитектора, год, стиль и материалы.'],
  ['04', 'Слияние', 'Каждое значение — утверждение с источниками и весом. Факт отдельно от гипотезы, конфликты видны.'],
  ['05', 'Скрининг', 'Класс уязвимости EMS-98 × сейсмичность площадки. Предварительно, без замены экспертизы.'],
  ['06', 'Своя модель', 'Обученная на каталоге модель предсказывает тип конструкции и находит похожие здания. Метрики — на странице «ИИ».'],
]

const QUICK: [string, string, string, string][] = [
  ['/assess', '01', 'Оценить здание', 'Кликните по любому дому на карте — ИИ оценит его по 9 критериям'],
  ['/atlas', '02', 'Атлас Алматы', 'Сейсмический риск всех зданий города, районы и тепловая карта'],
  ['/examples', '03', 'Каталог', 'Всемирно известные объекты с фото, генпланом и архитектором'],
  ['/map', '04', 'Карта объектов', 'Все объекты каталога на карте мира'],
  ['/timeline', '05', 'Хронология', 'Объекты на шкале времени по годам постройки'],
  ['/compare', '06', 'Сравнение', 'Два-три здания рядом по всем параметрам'],
  ['/stats', '07', 'Статистика', 'Распределения по стилям, конструкциям и рискам'],
  ['/ai', '08', 'ИИ-модель', 'Как обучена модель, точность, дерево решений, кластеры'],
]

export function QuickNav() {
  return (
    <nav className="quick-nav" aria-label="Быстрый переход">
      {QUICK.map(([to, n, title, sub]) => (
        <Link key={to} to={to} className="quick-tile">
          <span className="mono">{n}</span><b>{title} →</b><span className="sub">{sub}</span>
        </Link>
      ))}
    </nav>
  )
}

export function ObjectCards({ items }: { items: ShowcaseItem[] }) {
  return (
    <div className="cards">
      {items.map(it => (
        <Link key={it.slug} to={`/examples/${it.slug}`} className="card-obj">
          <div className="img">{it.photo ? <img src={thumb(it.photo.url, 500)} alt={it.name_ru} loading="lazy" /> : <div style={{ height: '100%', display: 'grid', placeItems: 'center' }} className="mono">нет фото</div>}</div>
          <div className="meta"><span>{[it.city, it.country].filter(Boolean).join(', ')}</span><span className="mono">{it.year ?? '—'}</span></div>
          <h3>{it.name_ru}{it.status === 'draft' ? ' · черновик' : ''}</h3>
          <div className="sub">{it.architects.slice(0, 2).join(', ') || 'архитектор не указан'}</div>
          <div className="tags">
            {it.structural_label && <span className="chip">{it.structural_label}</span>}
            {it.vulnerability_class && <span className="chip">EMS-98: {it.vulnerability_class}</span>}
            {it.risk_tier !== 'insufficient_data' && <span className="chip src">{TIER_LABEL[it.risk_tier]}</span>}
          </div>
          <div className="card-actions"><CompareButton slug={it.slug} small /></div>
        </Link>
      ))}
    </div>
  )
}

export default function Landing() {
  const [items, setItems] = useState<ShowcaseItem[]>([])
  const [q, setQ] = useState('')
  const nav = useNavigate()
  useEffect(() => { api.showcase().then(setItems).catch(() => {}) }, [])
  const hero = items.find(i => i.slug === 'sagrada-familia' && i.photo) ?? items.find(i => i.photo)

  return (
    <>
      <section className="hero">
        <div className="hero-text">
          <div>
            <span className="eyebrow">GASA Vision · прототип 2026</span>
            <h1>ArchVision <em>AI</em></h1>
            <p className="lead">Анализ архитектурного объекта по фотографии и открытым данным: конструктив, контекст, генплан и предварительный сейсмический скрининг. Каждый вывод — с источником и степенью достоверности.</p>
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
              <Link className="btn" to="/assess">Оценить здание на карте →</Link>
              <Link className="btn ghost" to="/atlas">Атлас Алматы</Link>
              <Link className="btn ghost" to="/examples">Смотреть разборы</Link>
            </div>
            {/* поиск сразу на главной: тестировщики КТ4 долго искали нужное здание */}
            <form className="hero-search" role="search" onSubmit={e => { e.preventDefault(); const v = q.trim(); nav(v ? `/examples?q=${encodeURIComponent(v)}` : '/examples') }}>
              <input value={q} onChange={e => setQ(e.target.value)} placeholder="Найти здание: Вознесенский собор, Байтерек…" aria-label="Найти здание в каталоге" />
              <button className="btn" type="submit">Найти</button>
            </form>
            <p className="sub hero-hint">✦ На странице любого здания есть кнопка «Спросить ИИ»: задайте вопрос об архитекторе, материалах или сейсмике.</p>
          </div>
          <div className="hero-meta">
            <div><b>{items.length || 8}</b><span className="label">разобранных объектов</span></div>
            <div><b>5</b><span className="label">открытых источников</span></div>
            <div><b>0</b><span className="label">значений без источника</span></div>
          </div>
        </div>
        <figure className="hero-photo">
          {hero && <>
            <img src={thumb(hero.photo!.url, 1280)} alt={hero.name_ru} />
            <Link className="hero-link" to={`/examples/${hero.slug}`} aria-label={`Открыть разбор: ${hero.name_ru}`} />
            <figcaption className="cap">
              <div><span className="eyebrow" style={{ color: 'rgba(255,255,255,.75)' }}>Разбор · {hero.city}</span><b>{hero.name_ru}</b></div>
              <Credit p={hero.photo!} light />
            </figcaption>
          </>}
        </figure>
      </section>

      <section className="section" style={{ paddingTop: 40, paddingBottom: 0 }}>
        <div className="wrap">
          <div className="sec-head"><span className="num">Быстрый переход</span><h2>Что можно сделать на сайте</h2></div>
          <QuickNav />
        </div>
      </section>

      <section className="section" id="examples">
        <div className="wrap">
          <div className="sec-head">
            <span className="num">01 / Каталог</span>
            <h2>Всемирно известные объекты, разобранные системой</h2>
            <p>Реальные фото с Wikimedia Commons, сведения из Wikidata и Википедии, генпланы по OpenStreetMap. Те же правила слияния и скрининга, что и для ваших загрузок.</p>
          </div>
          <ObjectCards items={items.slice(0, 8)} />
          <div style={{ marginTop: 24, display: 'flex', gap: 20, flexWrap: 'wrap' }}><Link className="arrow-link" to="/examples">Весь каталог ({items.length}) →</Link><Link className="arrow-link" to="/map">Карта объектов →</Link><Link className="arrow-link" to="/timeline">Хронология →</Link><Link className="arrow-link" to="/stats">Статистика →</Link></div>
        </div>
      </section>

      <section className="section" id="method">
        <div className="wrap">
          <div className="sec-head">
            <span className="num">02 / Метод</span>
            <h2>Как это работает</h2>
            <p>ИИ не выдаёт «ответ»: система собирает свидетельства из независимых источников и показывает, что подтверждено, что предполагается и где источники расходятся.</p>
          </div>
          <div className="steps">
            {STEPS.map(([n, t, d]) => <div key={n} className="step"><span className="label">{n}</span><h4>{t}</h4><p>{d}</p></div>)}
          </div>
        </div>
      </section>

      <section className="section" id="team">
        <div className="wrap team">
          <h2>GASA<br />Vision</h2>
          <div>
            <span className="eyebrow">Команда</span>
            <p style={{ fontSize: 17, lineHeight: 1.6, color: 'var(--ink-2)' }}>
              Проект ArchVision AI — инструмент для студентов-архитекторов и практиков: быстрый предпроектный разбор здания, сравнение аналогов
              и первичная оценка сейсмических рисков для регионов вроде Казахстана.
            </p>
            <p className="sub">Конструктивная и сейсмическая оценка — предварительный аналитический скрининг, не заменяющий инженерное обследование и экспертизу.</p>
          </div>
        </div>
      </section>

      <footer className="foot">
        <div className="wrap">
          <span>© 2026 GASA Vision · ArchVision AI</span>
          <span>Фото: Wikimedia Commons (авторы и лицензии на страницах объектов) · Карты: © участники OpenStreetMap, ODbL · Сведения: Wikidata (CC0), Википедия (CC BY-SA)</span>
        </div>
      </footer>
    </>
  )
}
