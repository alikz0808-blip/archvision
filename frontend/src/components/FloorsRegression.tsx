import { useEffect, useState } from 'react'
import { api, type RegressionT } from '../api'
import { HBars } from './kit'

const BUILDING_RU: Record<string, string> = {
  apartments: 'многоквартирный', house: 'частный дом', yes: 'тип не указан', residential: 'жилой', retail: 'магазин',
  commercial: 'коммерческое', school: 'школа', kindergarten: 'детсад', office: 'офис', detached: 'частный дом',
  garage: 'гараж', garages: 'гаражи', industrial: 'производство', university: 'вуз',
}

export default function FloorsRegression() {
  const [d, setD] = useState<RegressionT | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { api.mlRegression().then(setD).catch(e => setErr(e.message)) }, [])
  if (err) return <p className="sub">{err}</p>
  if (!d) return <span className="mono">Загрузка…</span>
  const k = d.metrics.knn, b = d.metrics.baseline
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 24 }}>
      <div className="kpis">
        <div className="kpi"><b>{d.n.toLocaleString('ru-RU')}</b><span className="label">зданий Алматы с этажностью в OSM — обучающая выборка</span></div>
        <div className="kpi"><b>±{k.mae.toFixed(2)}</b><span className="label">этажа — средняя ошибка (у базовой линии ±{b.mae.toFixed(2)})</span></div>
        <div className="kpi"><b>{Math.round(k.within * 100)}%</b><span className="label">прогнозов ошибаются не больше чем на 1 этаж</span></div>
        <div className="kpi"><b>{k.r2.toFixed(2)}</b><span className="label">R² — доля объяснённого разброса этажности</span></div>
      </div>
      <div className="grid-2">
        <div className="panel">
          <h3>Сравнение алгоритмов ({d.k_folds}-блочная кросс-валидация)</h3>
          <table className="data"><thead><tr><th>Алгоритм</th><th>MAE, эт.</th><th>R²</th><th>±1 этаж</th></tr></thead>
            <tbody>{d.comparison.map(r => <tr key={r.key}>
              <td>{r.key === 'knn' ? <b>{r.name}</b> : r.name}</td><td className="mono">{r.mae.toFixed(2)}</td>
              <td className="mono">{r.r2.toFixed(2)}</td><td className="mono">{Math.round(r.within * 100)}%</td></tr>)}</tbody></table>
          <p className="sub">kNN ищет 10 самых похожих зданий: рядом на карте, близких по площади и того же типа — и берёт их среднюю этажность. Он точнее линейной модели, потому что этажность сильно зависит от квартала: панельный микрорайон и частный сектор могут стоять через дорогу.</p>
        </div>
        <div className="panel">
          <h3>Что влияет на этажность (веса линейной модели)</h3>
          <HBars data={d.importance.slice(0, 8).map(i => [i.label, Math.abs(i.weight)] as [string, number])}
            color={l => (d.importance.find(i => i.label === l)?.weight ?? 0) >= 0 ? 'var(--accent)' : '#2f5d7c'} />
          <p className="sub">Красный — признак повышает прогноз, синий — понижает. Самый сильный признак — этажность соседних зданий в квартале 300 м.</p>
        </div>
      </div>
      <div className="panel">
        <h3>Примеры прогнозов на зданиях, которых модель не видела</h3>
        <table className="data"><thead><tr><th>Тип в OSM</th><th>Площадь пятна</th><th>На самом деле</th><th>Прогноз</th></tr></thead>
          <tbody>{d.examples.map((e, i) => <tr key={i}>
            <td>{BUILDING_RU[e.building ?? 'yes'] ?? e.building}</td><td className="mono">{e.area.toLocaleString('ru-RU')} м²</td>
            <td className="mono">{e.truth} эт.</td>
            <td className={`mono ${Math.abs(e.predicted - e.truth) <= 1 ? 'ok-mark' : 'bad-mark'}`}>{e.predicted.toFixed(1)} эт.</td></tr>)}</tbody></table>
        <p className="sub">Где применяется: в атласе Алматы и при оценке здания по клику на карте. Если в OSM этажности нет, индекс уязвимости считается по оценке модели, а в карточке видно, что это гипотеза ИИ, которую можно уточнить.</p>
      </div>
    </div>
  )
}
