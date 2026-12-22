import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, can, type MLPrediction, type MLStatus, type Similar } from '../api'
import { useAuth } from '../auth'
import { GROUP_COLOR, GROUP_LABEL, HBars, useToast } from '../components/kit'
import ActiveLearning from '../components/ActiveLearning'
import Anomalies from '../components/Anomalies'
import ClusterMap from '../components/ClusterMap'
import FloorsRegression from '../components/FloorsRegression'
import { ALGO_SHORT, AlgoComparison, DecisionTree } from '../components/ModelCompare'
import { fmtDate } from '../components/ui'
import Term from '../components/Term'

function LossCurve({ data }: { data: { epoch: number; loss: number }[] }) {
  if (data.length < 2) return null
  const W = 520, H = 180, P = 32
  const maxE = data[data.length - 1].epoch, maxL = Math.max(...data.map(d => d.loss)), minL = Math.min(...data.map(d => d.loss))
  const x = (e: number) => P + (e / maxE) * (W - 2 * P)
  const y = (l: number) => H - P - ((l - minL) / (maxL - minL || 1)) * (H - 2 * P)
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="Кривая обучения">
      <line x1={P} y1={H - P} x2={W - P} y2={H - P} stroke="#0b0c0e" /><line x1={P} y1={P} x2={P} y2={H - P} stroke="#0b0c0e" />
      <polyline fill="none" stroke="#1f2de6" strokeWidth="2" points={data.map(d => `${x(d.epoch)},${y(d.loss)}`).join(' ')} />
      {data.map(d => <circle key={d.epoch} cx={x(d.epoch)} cy={y(d.loss)} r="3" fill="#1f2de6" />)}
      <text x={P} y={P - 10} fontSize="11" fontFamily="JetBrains Mono">loss {maxL.toFixed(2)}</text>
      <text x={W - P} y={H - 10} fontSize="11" fontFamily="JetBrains Mono" textAnchor="end">эпоха {maxE}</text>
      <text x={W - P} y={y(minL) - 8} fontSize="11" fontFamily="JetBrains Mono" textAnchor="end">{minL.toFixed(3)}</text>
    </svg>
  )
}

const DEFAULT = { year: '1350', height_m: '50', floors: '', area_m2: '1500', building_type: 'religious', lat: '45', materials: ['камень'] as string[] }
const MATS = ['камень', 'кирпич', 'бетон', 'сталь', 'стекло', 'древесина', 'глина']

function Playground() {
  const [f, setF] = useState(DEFAULT)
  const [res, setRes] = useState<(MLPrediction & { similar: Similar[] }) | null>(null)
  const [err, setErr] = useState('')
  const run = async (e?: FormEvent) => {
    e?.preventDefault()
    try {
      const num = (v: string) => (v === '' ? null : Number(v))
      setRes(await api.mlPredict({ year: num(f.year), height_m: num(f.height_m), floors: num(f.floors), area_m2: num(f.area_m2),
        building_type: f.building_type || null, lat: num(f.lat), materials: f.materials }))
      setErr('')
    } catch (ex) { setErr((ex as Error).message) }
  }
  useEffect(() => { run() }, []) // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  return (
    <div className="two">
      <form className="form panel" onSubmit={run}>
        <h3>Опишите здание</h3>
        <div className="form-grid">
          <label>Год постройки<input type="number" value={f.year} onChange={set('year')} /></label>
          <label>Широта, °<input type="number" value={f.lat} onChange={set('lat')} /></label>
          <label>Высота, м<input type="number" value={f.height_m} onChange={set('height_m')} /></label>
          <label>Этажность<input type="number" value={f.floors} onChange={set('floors')} /></label>
          <label>Площадь пятна, м²<input type="number" value={f.area_m2} onChange={set('area_m2')} /></label>
          <label>Тип<select value={f.building_type} onChange={set('building_type')}>
            <option value="">не указан</option><option value="religious">Культовое</option><option value="residential_multi">Жилое</option>
            <option value="public">Общественное</option><option value="office">Офисное</option></select></label>
        </div>
        <div><span className="lbl-text">Материалы</span><div className="chips" style={{ marginTop: 6 }}>{MATS.map(m =>
          <button type="button" key={m} className={`chip-btn ${f.materials.includes(m) ? 'on' : ''}`}
            onClick={() => setF({ ...f, materials: f.materials.includes(m) ? f.materials.filter(x => x !== m) : [...f.materials, m] })}>{m}</button>)}</div></div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button className="btn" type="submit">Предсказать</button>
          <button className="btn ghost" type="button" onClick={() => setF({ ...DEFAULT, year: '1931', height_m: '381', floors: '102', area_m2: '8000', building_type: 'office', lat: '40.7', materials: ['сталь', 'стекло'] })}>Пример: небоскрёб 1930-х</button>
          <button className="btn ghost" type="button" onClick={() => setF({ ...DEFAULT, year: '1700', height_m: '35', area_m2: '400', lat: '62', materials: ['древесина'] })}>Пример: северный храм</button>
        </div>
        {err && <div className="form-error">{err}</div>}
      </form>
      <div>
        {res && <>
          <span className="eyebrow">Ответ модели v{res.version}</span>
          <div className="tier-big" style={{ color: GROUP_COLOR[res.group], margin: '8px 0 14px' }}>{res.label}</div>
          {Object.entries(res.probabilities).sort((a, b) => b[1] - a[1]).map(([g, p]) =>
            <div key={g} className="prob"><span>{GROUP_LABEL[g]}</span><span className="track"><i style={{ width: `${p * 100}%`, background: GROUP_COLOR[g] }} /></span><span className="mono">{(p * 100).toFixed(0)}%</span></div>)}
          <span className="eyebrow" style={{ marginTop: 14 }}>Как голосуют все четыре алгоритма</span>
          <div className="algo-votes" style={{ marginTop: 8 }}>
            {([['logreg', res.group, res.probabilities], ['knn', res.knn_group, res.knn_probabilities],
              ['tree', res.tree_group, res.tree_probabilities], ['mlp', res.mlp_group, res.mlp_probabilities]] as [string, string | undefined, Record<string, number> | undefined][])
              .filter(([, g]) => g).map(([k, g, ps]) => (
                <div key={k}><span className="mono">{ALGO_SHORT[k]}</span><b style={{ color: GROUP_COLOR[g!] }}>{GROUP_LABEL[g!]}</b>
                  <span className="sub">{ps ? `${Math.round((ps[g!] ?? 0) * 100)}%` : ''}</span></div>))}
          </div>
          {res.tree_path && res.tree_path.length > 0 && <p className="sub" style={{ marginTop: 10 }}>Путь по дереву: {res.tree_path.join(' → ')} → <b>{GROUP_LABEL[res.tree_group!]}</b></p>}
          <span className="eyebrow" style={{ marginTop: 18 }}>Главные причины</span>
          {res.contributions.map(c => <div key={c.feature} className="prob"><span>{c.label}</span>
            <span className="track"><i style={{ width: `${Math.min(100, Math.abs(c.value) * 25)}%`, background: c.value >= 0 ? 'var(--ok)' : 'var(--bad)' }} /></span>
            <span className="mono">{c.value > 0 ? '+' : ''}{c.value.toFixed(2)}</span></div>)}
          <span className="eyebrow" style={{ marginTop: 18 }}>Ближайшие объекты базы</span>
          {res.similar.map(s => <div key={s.slug} className="match"><Link to={`/examples/${s.slug}`}>{s.name_ru}</Link>
            <span className="mono">{(s.similarity * 100).toFixed(0)}%</span><span className="chip" style={{ color: GROUP_COLOR[s.group] }}>{GROUP_LABEL[s.group]}</span></div>)}
        </>}
      </div>
    </div>
  )
}

const AI_TASKS = [
  { kind: 'классификация', title: 'Тип несущей конструкции', href: '#ai-classify', text: 'Кладка, бетон, сталь или дерево — по году, высоте, материалам и типу здания. Четыре алгоритма, лучший — {acc} на кросс-валидации.' },
  { kind: 'регрессия', title: 'Этажность здания', href: '#ai-floors', text: 'Если в OSM нет этажности, kNN оценивает её по похожим зданиям квартала. Ошибка в среднем меньше этажа.' },
  { kind: 'без учителя', title: 'Группы похожих зданий', href: '#ai-clusters', text: 'k-средних и PCA сами находят группы, не зная правильных ответов.' },
  { kind: 'аномалии', title: 'Ошибки в данных', href: '#ai-anomalies', text: 'Расстояние Махаланобиса и проверки согласованности находят подозрительные записи каталога.' },
  { kind: 'активное обучение', title: 'Где нужен человек', href: '#ai-active', text: 'Модель показывает, где сомневается и где спорит с разметкой; редактор уточняет — модель переобучается.' },
  { kind: 'компьютерное зрение', title: 'Материал по фото', href: '/assess', text: 'На странице оценки нейросеть CLIP прямо в браузере определяет материал фасада по фотографии.' },
  { kind: 'оценка риска', title: 'Индекс уязвимости', href: '/assess', text: 'Макросейсмический метод: класс EMS-98, поправки на эпоху норм, этажность и форму плана → ожидаемый ущерб.' },
  { kind: 'языковая модель', title: 'Вопросы о зданиях', href: '', text: 'Кнопка «Спросить ИИ»: ответы по данным каталога со ссылками на источники.' },
]

export default function AiPage() {
  const { user } = useAuth()
  const [st, setSt] = useState<MLStatus | null>(null)
  const [busy, setBusy] = useState(false)
  const [onlyErrors, setOnlyErrors] = useState(false)
  const toast = useToast()
  const load = () => api.mlStatus().then(setSt)
  useEffect(() => { load() }, [])
  const train = async () => {
    setBusy(true)
    try { const m = await api.mlTrain(); toast(`Обучена версия v${m.version}: точность ${(m.accuracy * 100).toFixed(0)}%`); await load() }
    catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }
  const a = st?.active
  const met = a?.metrics
  const accs = (met?.comparison ?? []).filter(r => r.key !== 'baseline').map(r => r.accuracy)
  return (
    <>
      <section className="section">
        <div className="wrap">
          <div className="sec-head">
            <span className="num">ИИ / 01</span>
            <h2>Какие задачи решает ИИ</h2>
            <p>В ArchVision не одна модель, а несколько — под разные задачи. Почти всё написано с нуля, без готовых ML-библиотек, и проверено <Term k="cv">кросс-валидацией</Term>.</p>
          </div>
          <div className="ai-tasks">
            {AI_TASKS.map(t => { const body = <><span className="label">{t.kind}</span><h4>{t.title}</h4><p>{t.text.replace('лучший — {acc}', accs.length ? `лучший — ${(Math.max(...accs) * 100).toFixed(1).replace('.', ',')}%` : 'сравнение')}</p></>
              return t.href.startsWith('/') ? <Link key={t.title} className="step" to={t.href}>{body}</Link>
                : t.href ? <a key={t.title} className="step" href={t.href}>{body}</a> : <div key={t.title} className="step">{body}</div> })}
          </div>
        </div>
      </section>

      <section className="section" id="ai-classify">
        <div className="wrap">
          <div className="sec-head">
            <span className="num">ИИ / 02</span>
            <h2>Своя обучаемая модель</h2>
            <p>ArchVision учится на собственной базе: по году, высоте, материалам, типу здания и широте предсказывает, из чего сделана несущая конструкция — кладка, бетон, сталь или дерево. Модель написана с нуля, без готовых ML-библиотек.</p>
          </div>
          <div className="steps cols-5">
            <div className="step"><span className="label">1 · данные</span><h4>{st?.available_samples ?? '…'} объектов</h4><p>Объекты каталога с указанной несущей системой — это «учитель» (<Term k="labels">метки</Term>).</p></div>
            <div className="step"><span className="label">2 · признаки</span><h4>{st?.features.length ?? 26} чисел</h4><p>Год, высота и площадь (логарифм), флаги материалов и главный материал, тип, широта, признаки «значение неизвестно».</p></div>
            <div className="step"><span className="label">3 · модели</span><h4>4 алгоритма</h4><p>Логистическая регрессия, k ближайших соседей, дерево решений и нейросеть — все написаны с нуля.</p></div>
            <div className="step"><span className="label">4 · обучение</span><h4><Term k="gd">Градиентный спуск</Term></h4><p>500 <Term k="epoch">эпох</Term>, минимизация <Term k="xent">кросс-энтропии</Term> с <Term k="l2">L2-регуляризацией</Term> против <Term k="overfit">переобучения</Term>.</p></div>
            <div className="step"><span className="label">5 · проверка</span><h4>{met?.k_folds ?? 5}-блочная CV</h4><p>Каждый объект предсказывается моделью, которая его не видела.</p></div>
          </div>
          <pre className="panel mono" style={{ marginTop: 24, fontSize: 12.5, whiteSpace: 'pre-wrap', lineHeight: 1.8 }}>
{`z_k = w_k · x + b_k                    — балл класса k (x — стандартизованные признаки)
P(k | x) = exp(z_k) / Σ_j exp(z_j)     — softmax: баллы → вероятности
L = −(1/n) Σ log P(y_i | x_i) + λ‖W‖²   — кросс-энтропия + L2
w ← w − η · ∂L/∂w                       — шаг градиентного спуска (η = 0.3, λ = 0.02)`}
          </pre>
        </div>
      </section>

      {met && a && <section className="section">
        <div className="wrap">
          <div className="sec-head"><span className="num">ИИ / 03</span><h2>Насколько хорошо работает</h2>
            <p>Обучено {fmtDate(a.trained_at)} на {a.n_samples} объектах за {met.train_seconds} с. Сравниваем с <Term k="baseline">базовой линией</Term> «всегда самый частый класс» — модель имеет смысл, только если она её обгоняет.</p></div>
          <div className="kpis">
            <div className="kpi"><b>{(met.logreg.accuracy * 100).toFixed(0)}%</b><span className="label">точность · логистическая регрессия</span></div>
            <div className="kpi"><b>{(met.knn.accuracy * 100).toFixed(0)}%</b><span className="label">точность · kNN (k=5)</span></div>
            <div className="kpi"><b>{(met.baseline.accuracy * 100).toFixed(0)}%</b><span className="label">базовая линия</span></div>
            <div className="kpi"><b>{(met.train_accuracy_logreg * 100).toFixed(0)}%</b><span className="label">на обучающих данных</span></div>
          </div>
          <p className="sub" style={{ marginTop: 10 }}>Разница между точностью на обучающих данных и на кросс-валидации показывает <Term k="overfit">переобучение</Term>: чем она больше, тем сильнее модель «запомнила» примеры вместо закономерностей.</p>
          <div className="grid-2" style={{ marginTop: 24 }}>
            <div className="panel"><h3><Term k="confusion">Матрица ошибок</Term> (строки — правда, столбцы — прогноз)</h3>
              <table className="cm"><thead><tr><th /> {met.classes.map(c => <th key={c}>{GROUP_LABEL[c]}</th>)}</tr></thead>
                <tbody>{met.logreg.confusion.map((row, i) => <tr key={i}><th>{GROUP_LABEL[met.classes[i]]}</th>{row.map((v, j) =>
                  <td key={j} style={{ background: i === j ? `rgba(63,107,75,${0.1 + v / 12})` : v ? `rgba(163,54,31,${0.08 + v / 12})` : undefined }}>{v}</td>)}</tr>)}</tbody></table>
              <table className="data" style={{ marginTop: 16 }}><thead><tr><th>Класс</th><th><Term k="precision">Точность</Term></th><th><Term k="recall">Полнота</Term></th><th><Term k="f1">F1</Term></th><th>Объектов</th></tr></thead>
                <tbody>{met.classes.map(c => { const p = met.logreg.per_class[c]; return <tr key={c}><td>{GROUP_LABEL[c]}</td><td>{p.precision}</td><td>{p.recall}</td><td>{p.f1}</td><td>{p.support}</td></tr> })}</tbody></table>
            </div>
            <div className="panel"><h3>Кривая обучения (<Term k="loss">функция потерь</Term>)</h3><LossCurve data={met.loss_history} />
              <h3 style={{ marginTop: 20 }}>Важность признаков</h3>
              <HBars data={met.importance.slice(0, 10).map(i => [i.label, i.weight])} color="var(--accent)" /></div>
          </div>
        </div>
      </section>}

      {met?.comparison && <section className="section">
        <div className="wrap">
          <div className="sec-head"><span className="num">ИИ / 04</span><h2>Сравнение алгоритмов</h2>
            <p>Четыре алгоритма обучены на одних и тех же данных и проверены одной и той же кросс-валидацией. Основным в каталоге остаётся логистическая регрессия: она почти так же точна и при этом объясняет свой ответ.</p></div>
          <AlgoComparison met={met} />
          {met.tree_structure && <div className="panel" style={{ marginTop: 24 }}>
            <h3>Дерево решений: как оно рассуждает (глубина {met.tree_depth}, листьев {met.tree_leaves})</h3>
            <p className="sub" style={{ marginTop: -8 }}>В каждом узле дерево задаёт вопрос, лучше всего разделяющий здания по типу конструкции (минимум <Term k="gini">неоднородности Джини</Term>). Полоска в листе — состав объектов.</p>
            <div className="tree-wrap"><DecisionTree node={met.tree_structure} /></div>
          </div>}
          {met.mlp_loss_history && <div className="grid-2" style={{ marginTop: 24 }}>
            <div className="panel"><h3>Нейросеть: {st?.features.length ?? 26} → {met.mlp_hidden} → {met.classes.length}</h3>
              <p className="sub">Вход — {st?.features.length ?? 26} признаков, скрытый слой из {met.mlp_hidden} нейронов с активацией <Term k="tanh">tanh</Term>, выход — <Term k="softmax">softmax</Term> по {met.classes.length} классам. Обучение — <Term k="backprop">обратное распространение ошибки</Term>, 1500 <Term k="epoch">эпох</Term>.</p>
              <LossCurve data={met.mlp_loss_history} /></div>
            <div className="panel"><h3>Что из этого следует</h3>
              <p className="sub">Нейросеть и kNN достигают 100% на обучающих данных, но на новых зданиях их точность ниже — это и есть переобучение. На 68 объектах сложная модель почти не выигрывает у простой: для маленьких данных важнее качество признаков, чем сложность алгоритма.</p></div>
          </div>}
        </div>
      </section>}

      <section className="section" id="ai-clusters">
        <div className="wrap">
          <div className="sec-head"><span className="num">ИИ / 05</span><h2>Обучение без учителя</h2>
            <p>Здесь модель не знает правильных ответов. Метод <Term k="kmeans">k-средних</Term> сам делит здания на группы по сходству признаков, а метод главных компонент (<Term k="pca">PCA</Term>) сжимает {st?.features.length ?? 26} признаков до двух осей, чтобы их можно было нарисовать. Потом сравниваем найденные группы с настоящими типами конструкций.</p></div>
          <ClusterMap />
        </div>
      </section>

      <section className="section" id="ai-floors">
        <div className="wrap">
          <div className="sec-head"><span className="num">ИИ / 06</span><h2><Term k="regression">Регрессия</Term>: этажность зданий</h2>
            <p>У 9 из 10 зданий Алматы в OpenStreetMap не указана этажность, а от неё зависит индекс уязвимости. Вторая обучаемая модель предсказывает уже не класс, а число — сколько у здания этажей, — по месту на карте, площади пятна и типу.</p></div>
          <FloorsRegression />
        </div>
      </section>

      <section className="section" id="ai-anomalies">
        <div className="wrap">
          <div className="sec-head"><span className="num">ИИ / 07</span><h2>Поиск аномалий и ошибок в данных</h2>
            <p>Данные из Wikidata и OSM иногда ошибаются. ИИ просматривает каталог и показывает записи, которые выбиваются из общей картины или противоречат сами себе, — редактор проверяет их первыми.</p></div>
          <Anomalies />
        </div>
      </section>

      {a && <section className="section" id="ai-active">
        <div className="wrap">
          <div className="sec-head"><span className="num">ИИ / 08</span><h2><Term k="active">Активное обучение</Term></h2>
            <p>Модель сама показывает, где ей нужна помощь человека: на каких объектах она сомневается и где спорит с разметкой. Редактор уточняет метки, модель переобучается — цикл «человек + ИИ».</p></div>
          <ActiveLearning onRetrained={load} />
        </div>
      </section>}

      {a && <section className="section">
        <div className="wrap">
          <div className="sec-head"><span className="num">ИИ / 09</span><h2>Прогнозы по объектам</h2><p>Каждый прогноз сделан моделью, не видевшей этот объект при обучении (кросс-валидация).</p></div>
          <div className="toolbar"><span className="mono">Ошибок: {a.predictions.filter(p => p.logreg !== p.label).length} из {a.predictions.length}</span>
            <button className={`chip-btn ${onlyErrors ? 'on' : ''}`} onClick={() => setOnlyErrors(!onlyErrors)}>Только ошибки</button></div>
          <table className="data"><thead><tr><th>Объект</th><th>Эталон</th><th>Регрессия</th><th>p</th><th>kNN</th><th>Дерево</th><th>Нейросеть</th></tr></thead>
            <tbody>{a.predictions.filter(p => !onlyErrors || p.logreg !== p.label).map(p => <tr key={p.slug}>
              <td><Link to={`/examples/${p.slug}`}>{p.name}</Link></td><td>{GROUP_LABEL[p.label]}</td>
              <td className={p.logreg === p.label ? 'ok-mark' : 'bad-mark'}>{GROUP_LABEL[p.logreg]} {p.logreg === p.label ? '✓' : '✕'}</td>
              <td className="mono">{p.logreg_p.toFixed(2)}</td>
              <td className={p.knn === p.label ? 'ok-mark' : 'bad-mark'}>{GROUP_LABEL[p.knn]}</td>
              <td className={p.tree === p.label ? 'ok-mark' : 'bad-mark'}>{p.tree ? GROUP_LABEL[p.tree] : '—'}</td>
              <td className={p.mlp === p.label ? 'ok-mark' : 'bad-mark'}>{p.mlp ? GROUP_LABEL[p.mlp] : '—'}</td></tr>)}</tbody></table>
        </div>
      </section>}

      <section className="section" id="ai-sandbox">
        <div className="wrap">
          <div className="sec-head"><span className="num">ИИ / 10</span><h2>Песочница</h2><p>Задайте признаки вымышленного или реального здания — модель объяснит прогноз и покажет похожие объекты базы.</p></div>
          {a ? <Playground /> : <p className="sub">Модель ещё не обучена: нужно минимум {st?.min_samples} объектов с указанной несущей системой (сейчас {st?.available_samples}).</p>}
        </div>
      </section>

      <section className="section" style={{ borderBottom: 0 }}>
        <div className="wrap">
          <div className="sec-head"><span className="num">ИИ / 11</span><h2>Версии модели</h2>
            <p>Каждое обучение сохраняется отдельной версией. Активная версия используется в каталоге и при анализе загруженных фото.</p></div>
          {can(user, 'ml_train') && <button className="btn" disabled={busy} onClick={train} style={{ marginBottom: 16 }}>{busy ? 'Обучение…' : 'Обучить на текущей базе'}</button>}
          <table className="data"><thead><tr><th>Версия</th><th>Обучена</th><th>Объектов</th><th>Регрессия</th><th>kNN</th><th>База</th><th /></tr></thead>
            <tbody>{st?.versions.map(v => <tr key={v.id}><td>v{v.version} {v.active && <span className="chip verified">активна</span>}</td>
              <td>{fmtDate(v.trained_at)}</td><td>{v.n_samples}</td><td>{(v.accuracy * 100).toFixed(0)}%</td><td>{(v.knn_accuracy * 100).toFixed(0)}%</td>
              <td>{(v.baseline_accuracy * 100).toFixed(0)}%</td>
              <td>{!v.active && can(user, 'ml_train') && <button className="pill" onClick={async () => { await api.mlActivate(v.id); toast(`Активна v${v.version}`); load() }}>Сделать активной</button>}</td></tr>)}</tbody></table>
        </div>
      </section>
    </>
  )
}
