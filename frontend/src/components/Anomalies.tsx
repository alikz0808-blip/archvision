import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type AnomaliesT } from '../api'

function D2Chart({ values, threshold }: { values: number[]; threshold: number }) {
  const W = 520, H = 120, P = 28
  const max = Math.max(threshold * 1.6, ...values)
  const x = (v: number) => P + (Math.log1p(v) / Math.log1p(max)) * (W - 2 * P)
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Распределение расстояния Махаланобиса">
      <line x1={P} x2={W - P} y1={H - P} y2={H - P} stroke="#c3beb5" />
      <line x1={x(threshold)} x2={x(threshold)} y1={12} y2={H - P} stroke="#b3401c" strokeDasharray="4 3" />
      <text x={x(threshold) - 6} y={22} fontSize="10.5" textAnchor="end" fontFamily="JetBrains Mono" fill="#b3401c">порог χ² 0,99 = {threshold} →</text>
      {values.map((v, i) => <circle key={i} cx={x(v)} cy={H - P - 10 - (i % 5) * 9} r="3.5"
        fill={v > threshold ? '#b3401c' : '#2f5d7c'} opacity={0.75} />)}
      {[1, 5, 15, 50, 150].filter(t => t <= max).map(t => <text key={t} x={x(t)} y={H - 8} fontSize="10" textAnchor="middle" fontFamily="JetBrains Mono">{t}</text>)}
    </svg>
  )
}

export default function Anomalies() {
  const [d, setD] = useState<AnomaliesT | null>(null)
  const [err, setErr] = useState('')
  useEffect(() => { api.mlAnomalies().then(setD).catch(e => setErr(e.message)) }, [])
  if (err) return <p className="sub">{err}</p>
  if (!d) return <span className="mono">Загрузка…</span>
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 24 }}>
      <div className="grid-2">
        <div className="panel">
          <h3>Насколько объект необычен</h3>
          <D2Chart values={d.distribution} threshold={d.threshold} />
          <p className="sub">Каждая точка — объект каталога. По горизонтали — расстояние Махаланобиса по признакам «{d.dims.join(', ').toLowerCase()}»: оно учитывает связи между ними (высокое здание с одним этажом необычно, хотя по отдельности обе величины встречаются). Правее порога — {d.outliers} из {d.n}.</p>
        </div>
        <div className="panel">
          <h3>Три проверки</h3>
          <div className="steps" style={{ gridTemplateColumns: '1fr', gap: 10 }}>
            <div className="step"><span className="label">1</span><h4>Статистика</h4><p>Объект далеко от остальных в пространстве признаков — редкий или с ошибкой в числах.</p></div>
            <div className="step"><span className="label">2</span><h4>Согласованность</h4><p>Высота на этаж, материал и эпоха, материал и несущая система не противоречат друг другу.</p></div>
            <div className="step"><span className="label">3</span><h4>Спор моделей с меткой</h4><p>Модели, не видевшие объект при обучении, уверенно предсказывают другой тип конструкции.</p></div>
          </div>
        </div>
      </div>
      <div className="panel">
        <h3>Что стоит проверить ({d.items.length})</h3>
        <p className="sub" style={{ marginTop: -8 }}>Необычный — не значит ошибочный: древние храмы и башни и правда отличаются от остальных. Но так нашлась настоящая ошибка — у башен Петронас высота стояла в футах (1483 вместо 452 м); после исправления запись из списка ушла.</p>
        <table className="data"><thead><tr><th>Объект</th><th>Необычность</th><th>Чем выделяется</th><th>Замечания</th></tr></thead>
          <tbody>{d.items.slice(0, 20).map(it => <tr key={it.slug}>
            <td><Link to={`/examples/${it.slug}`}><b>{it.name}</b></Link><div className="sub">{it.city} · {it.year ?? '—'}</div></td>
            <td className={`mono ${it.outlier ? 'bad-mark' : ''}`}>{it.d2.toFixed(1)}{it.outlier ? ' выброс' : ''}</td>
            <td className="sub">{it.why.map(w => `${w.label}: ${w.z > 0 ? 'выше' : 'ниже'} нормы (${Math.abs(w.z).toFixed(1)}σ)`).join('; ') || '—'}</td>
            <td>{it.issues.length ? it.issues.map((x, i) => <div key={i} className={x.severity === 'error' ? 'bad-mark' : ''} style={{ fontSize: 13.5 }}>{x.severity === 'error' ? '✕ ' : '? '}{x.text}</div>)
              : <span className="sub">только статистика</span>}</td></tr>)}</tbody></table>
      </div>
    </div>
  )
}
