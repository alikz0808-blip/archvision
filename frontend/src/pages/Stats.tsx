import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type MLStatus, type Stats as StatsT } from '../api'
import { GROUP_COLOR, HBars, VBars } from '../components/kit'

const GROUP_BY_LABEL: Record<string, string> = {
  'Кладка (камень, кирпич, глина)': GROUP_COLOR.masonry, 'Бетон и железобетон': GROUP_COLOR.concrete,
  'Сталь и металл': GROUP_COLOR.steel, 'Дерево': GROUP_COLOR.timber,
}

export default function Stats() {
  const [s, setS] = useState<StatsT | null>(null)
  const [ml, setMl] = useState<MLStatus | null>(null)
  useEffect(() => { api.stats().then(setS); api.mlStatus().then(setMl) }, [])
  if (!s) return <div className="wrap" style={{ padding: 48 }}><span className="mono">Загрузка…</span></div>
  const acc = ml?.active
  return (
    <section className="section">
      <div className="wrap">
        <div className="sec-head">
          <span className="num">Дашборд</span>
          <h2>Статистика базы</h2>
          <p>Сводка по всем опубликованным объектам каталога: что есть в базе, насколько надёжны сведения и как работает модель.</p>
        </div>
        <div className="kpis">
          <div className="kpi"><b>{s.objects}</b><span className="label">объектов</span></div>
          <div className="kpi"><b>{s.claims}</b><span className="label">утверждений</span></div>
          <div className="kpi"><b>{Math.round(s.facts_share * 100)}%</b><span className="label">из них факты</span></div>
          <div className="kpi"><b>{acc ? `${Math.round(acc.accuracy * 100)}%` : '—'}</b><span className="label">точность модели (кросс-валидация)</span></div>
        </div>
        <div className="grid-2" style={{ marginTop: 32 }}>
          <div className="panel"><h3>По несущей системе</h3><HBars data={s.by_structure} color={l => GROUP_BY_LABEL[l] ?? 'var(--ink)'} /></div>
          <div className="panel"><h3>По эпохам</h3><VBars data={s.by_era.map(([l, v]) => [l.replace(/ \(.+\)/, ''), v])} /></div>
          <div className="panel"><h3>Класс уязвимости EMS-98</h3><VBars data={s.by_vclass} /></div>
          <div className="panel"><h3>Страны (топ-10)</h3><HBars data={s.by_country} /></div>
          <div className="panel"><h3>Источники свидетельств</h3><HBars data={s.by_source} color="var(--accent)" /></div>
          <div className="panel"><h3>Самые высокие</h3><HBars data={s.tallest.map(t => [t.name, t.height])} unit=" м" /></div>
          <div className="panel"><h3>Архитекторы с несколькими объектами</h3><HBars data={s.top_architects} /></div>
          <div className="panel"><h3>Класс сейсмического скрининга</h3><HBars data={s.by_tier} />
            <p className="sub">Класс риска выводится только там, где известна сейсмичность площадки. Опорные зоны добавляются в админке.</p></div>
        </div>
        <p className="sub" style={{ marginTop: 24 }}>Средняя достоверность разбора — {s.avg_confidence.toFixed(2)}. <Link to="/ai">Подробнее о модели →</Link></p>
      </div>
    </section>
  )
}
