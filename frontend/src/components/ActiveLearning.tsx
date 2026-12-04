import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, can, type ActiveLearningT, type CurvePoint, type Vocab } from '../api'
import { useAuth } from '../auth'
import { GROUP_COLOR, GROUP_LABEL, useToast } from './kit'
import { ALGO_SHORT } from './ModelCompare'

function CurveChart({ pts }: { pts: CurvePoint[] }) {
  const W = 520, H = 220, P = 36
  const n0 = pts[0].n, n1 = pts[pts.length - 1].n
  const x = (n: number) => P + ((n - n0) / (n1 - n0 || 1)) * (W - 2 * P)
  const y = (v: number) => H - P - v * (H - 2 * P)
  const line = (k: keyof CurvePoint) => pts.map(p => `${x(p.n)},${y(p[k] as number)}`).join(' ')
  const band = [...pts.map(p => `${x(p.n)},${y(p.logreg_max)}`), ...[...pts].reverse().map(p => `${x(p.n)},${y(p.logreg_min)}`)].join(' ')
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Кривая обучения">
      {[0.25, 0.5, 0.75, 1].map(v => <g key={v}><line x1={P} x2={W - P} y1={y(v)} y2={y(v)} stroke="#ebe8e2" />
        <text x={P - 6} y={y(v) + 4} fontSize="10" textAnchor="end" fontFamily="JetBrains Mono">{v * 100}%</text></g>)}
      <polygon points={band} fill="rgba(179,64,28,.12)" />
      <polyline points={line('baseline')} fill="none" stroke="#c3beb5" strokeWidth="2" strokeDasharray="4 3" />
      <polyline points={line('knn')} fill="none" stroke="#2f5d7c" strokeWidth="2" />
      <polyline points={line('logreg')} fill="none" stroke="#b3401c" strokeWidth="2.5" />
      {pts.map(p => <g key={p.n}><circle cx={x(p.n)} cy={y(p.logreg)} r="3.5" fill="#b3401c" />
        <text x={x(p.n)} y={H - P + 16} fontSize="10" textAnchor="middle" fontFamily="JetBrains Mono">{p.n}</text></g>)}
      <text x={W - P} y={H - 4} fontSize="10" textAnchor="end" fontFamily="JetBrains Mono" fill="#6e6c68">объектов в обучении →</text>
      <text x={P} y={14} fontSize="10.5" fontFamily="JetBrains Mono" fill="#b3401c">— регрессия (полоса — разброс)</text>
      <text x={P + 210} y={14} fontSize="10.5" fontFamily="JetBrains Mono" fill="#2f5d7c">— kNN</text>
      <text x={P + 270} y={14} fontSize="10.5" fontFamily="JetBrains Mono" fill="#9a958d">- - базовая линия</text>
    </svg>
  )
}

export default function ActiveLearning({ onRetrained }: { onRetrained: () => void }) {
  const { user } = useAuth()
  const editor = can(user, 'catalog_edit')
  const [d, setD] = useState<ActiveLearningT | null>(null)
  const [vocab, setVocab] = useState<Vocab | null>(null)
  const [curve, setCurve] = useState<CurvePoint[] | null>(null)
  const [busy, setBusy] = useState('')
  const [pick, setPick] = useState<Record<number, string>>({})
  const [err, setErr] = useState('')
  const toast = useToast()
  const load = () => api.activeLearning().then(setD).catch(e => setErr(e.message))
  useEffect(() => { load(); api.vocab().then(setVocab) }, [])

  const setLabel = async (id: number, name: string) => {
    const v = pick[id]
    if (!v) { toast('Выберите несущую систему'); return }
    await api.adminUpdate(id, { structural_system: v, structural_note: 'Уточнено через активное обучение' })
    toast(`Метка «${name}» сохранена — переобучите модель, чтобы она учла её`); setPick({ ...pick, [id]: '' }); load()
  }
  const retrain = async () => {
    setBusy('train')
    try { const m = await api.mlTrain(); toast(`Версия v${m.version}: точность ${Math.round(m.accuracy * 100)}%`); setCurve(null); await load(); onRetrained() }
    catch (e) { toast((e as Error).message) } finally { setBusy('') }
  }
  const systems = Object.entries(vocab?.structural_systems ?? {}).filter(([k]) => k !== 'unknown')
  const select = (id: number) => (
    <span className="form" style={{ display: 'flex', gap: 6 }}>
      <select value={pick[id] ?? ''} onChange={e => setPick({ ...pick, [id]: e.target.value })} style={{ height: 34 }}>
        <option value="">— несущая система —</option>{systems.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
    </span>)

  if (err) return <p className="sub">{err}</p>
  if (!d) return <span className="mono">Загрузка…</span>
  const hist = d.history
  return (
    <div style={{ display: 'grid', gap: 24 }}>
      <div className="steps" style={{ gridTemplateColumns: 'repeat(4, 1fr)' }}>
        <div className="step"><span className="label">1</span><h4>Модель сомневается</h4><p>Находим объекты, где вероятности классов близки (высокая энтропия), или где модель спорит с меткой.</p></div>
        <div className="step"><span className="label">2</span><h4>Человек уточняет</h4><p>Редактор проверяет источники и ставит или исправляет метку несущей системы.</p></div>
        <div className="step"><span className="label">3</span><h4>Переобучение</h4><p>Новая версия модели учится на уточнённых данных.</p></div>
        <div className="step"><span className="label">4</span><h4>Сравнение версий</h4><p>Смотрим, выросла ли точность. Цикл повторяется.</p></div>
      </div>

      <div className="panel">
        <h3>Объекты без метки — по неуверенности модели</h3>
        {d.unlabeled.length === 0
          ? <p className="sub">Все опубликованные объекты размечены. Добавьте новый объект через «Админка → Добавить объект», не указывая несущую систему, — он появится здесь, и модель подскажет, насколько она в нём уверена.</p>
          : <table className="data"><thead><tr><th>Объект</th><th>Неуверенность</th><th>Модель думает</th><th>Голоса</th><th /></tr></thead>
            <tbody>{d.unlabeled.map(u => <tr key={u.id}>
              <td><Link to={`/examples/${u.slug}`}><b>{u.name}</b></Link><div className="sub">{u.city} · {u.year ?? '—'}</div></td>
              <td style={{ width: 180 }}><div className="prob" style={{ gridTemplateColumns: '1fr 44px', margin: 0 }}><span className="track"><i style={{ width: `${u.entropy * 100}%`, background: 'var(--accent)' }} /></span><span className="mono">{u.entropy.toFixed(2)}</span></div></td>
              <td>{u.top.map(t => <div key={t.group}><span style={{ color: GROUP_COLOR[t.group] }}>{GROUP_LABEL[t.group]}</span> <span className="mono">{Math.round(t.p * 100)}%</span></div>)}</td>
              <td className="sub">{Object.entries(u.votes).filter(([, g]) => g).map(([a, g]) => `${ALGO_SHORT[a]}: ${GROUP_LABEL[g!]}`).join(' · ')}</td>
              <td>{editor && <div className="row-actions">{select(u.id)}<button className="pill" onClick={() => setLabel(u.id, u.name)}>Сохранить</button></div>}</td>
            </tr>)}</tbody></table>}
      </div>

      <div className="panel">
        <h3>Модель спорит с меткой ({d.disputes.length})</h3>
        <p className="sub" style={{ marginTop: -8 }}>Объекты, на которых модель (не видя их при обучении) ошиблась. Если с ней согласны и другие алгоритмы — стоит перепроверить метку или признаки: иногда ошибается не модель, а разметка.</p>
        <table className="data"><thead><tr><th>Объект</th><th>Метка</th><th>Прогноз</th><th>Уверенность</th><th>Согласны</th><th>Обоснование метки</th><th /></tr></thead>
          <tbody>{d.disputes.map(x => <tr key={x.id}>
            <td><Link to={`/examples/${x.slug}`}><b>{x.name}</b></Link></td>
            <td style={{ color: GROUP_COLOR[x.label] }}>{x.label_ru}</td>
            <td style={{ color: GROUP_COLOR[x.predicted] }}>{x.predicted_ru}</td>
            <td className="mono">{Math.round(x.p * 100)}%</td>
            <td className={x.agree >= 2 ? 'bad-mark' : ''}>{x.agree} из 3</td>
            <td className="sub" style={{ maxWidth: 260 }}>{x.note ?? '—'}</td>
            <td>{editor && <div className="row-actions">{select(x.id)}<button className="pill" onClick={() => setLabel(x.id, x.name)}>Исправить</button></div>}</td>
          </tr>)}</tbody></table>
      </div>

      <div className="grid-2">
        <div className="panel">
          <h3>Сколько данных нужно модели</h3>
          {curve ? <CurveChart pts={curve} /> : <p className="sub">Кривая обучения: модель обучается на 30%, 45%… 100% каталога, и для каждого объёма мерим точность (среднее по 5 случайным выборкам).</p>}
          {curve && <p className="sub">Если кривая ещё растёт к правому краю, новые размеченные объекты продолжат повышать точность.</p>}
          <button className="btn ghost" disabled={busy === 'curve'} onClick={async () => {
            setBusy('curve'); try { setCurve((await api.learningCurve()).points) } catch (e) { toast((e as Error).message) } finally { setBusy('') }
          }}>{busy === 'curve' ? 'Считаю (≈10 с)…' : curve ? 'Пересчитать' : 'Построить кривую обучения'}</button>
        </div>
        <div className="panel">
          <h3>Точность по версиям модели</h3>
          {hist.map(h => <div key={h.version} className="prob" style={{ gridTemplateColumns: '120px 1fr 54px' }}>
            <span>v{h.version} · {h.n} объ.{h.version === d.version ? ' ●' : ''}</span>
            <span className="track"><i style={{ width: `${h.accuracy * 100}%`, background: h.version === d.version ? 'var(--ok)' : 'var(--ink)' }} /></span>
            <span className="mono">{Math.round(h.accuracy * 100)}%</span></div>)}
          {can(user, 'ml_train') && <button className="btn" style={{ marginTop: 12 }} disabled={busy === 'train'} onClick={retrain}>{busy === 'train' ? 'Обучение…' : 'Переобучить на уточнённых данных'}</button>}
          {!editor && <p className="sub">Уточнять метки и переобучать модель могут редактор и администратор.</p>}
        </div>
      </div>
    </div>
  )
}
