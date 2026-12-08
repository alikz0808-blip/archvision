import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, download, type Building, type Claim, type Diff, type RunFull } from '../api'
import { useAuth } from '../auth'
import { AuthedImage, ConfBar, Icon, Ring, StatusChip, TIER_COLOR, fmtDate } from '../components/ui'

const TABS = [['overview', 'Сводка'], ['evidence', 'Доказательства'], ['seismic', 'Сейсмика'], ['versions', 'Версии']] as const
type Tab = typeof TABS[number][0]
const MODULE_NAMES: Record<string, string> = { M0: 'Ingest', M1: 'Классификация', M2: 'Геолокация', M3: 'Знания', ML: 'Своя модель', M5: 'Сейсмика' }
const MODULE_STATUS: Record<string, string> = { done: 'готово', cached: 'из кеша', partial: 'частично', skipped: 'пропущен', failed: 'ошибка' }
const TRIGGERS: Record<string, string> = { initial: 'первичный анализ', claim_asserted: 'ручное утверждение', manual_rerun: 'повторный прогон' }

export default function Studio() {
  const { id } = useParams()
  const buildingId = Number(id)
  const nav = useNavigate()
  const { user, meta } = useAuth()
  const [b, setB] = useState<Building | null>(null)
  const [runId, setRunId] = useState<number | null>(null)
  const [run, setRun] = useState<RunFull | null>(null)
  const [tab, setTab] = useState<Tab>('overview')
  const [openClaim, setOpenClaim] = useState<Claim | null>(null)
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')

  const flash = (m: string) => { setToast(m); setTimeout(() => setToast(''), 2800) }

  const loadBuilding = useCallback(async (pickLatest = false) => {
    const nb = await api.building(buildingId)
    setB(nb)
    if (pickLatest || runId == null) setRunId(nb.latest_run?.id ?? null)
    return nb
  }, [buildingId, runId])

  useEffect(() => { loadBuilding(true).catch(e => setError(e.message)) }, [buildingId]) // eslint-disable-line react-hooks/exhaustive-deps

  // Загрузка выбранного прогона; пока он в работе — опрос раз в 1.5 с
  useEffect(() => {
    if (!runId) return
    let alive = true
    let timer: ReturnType<typeof setTimeout>
    const tick = async () => {
      try {
        const r = await api.run(runId)
        if (!alive) return
        setRun(r)
        if (r.status === 'queued' || r.status === 'running') timer = setTimeout(tick, 1500)
        else loadBuilding().catch(() => {})
      } catch (e) { if (alive) setError((e as Error).message) }
    }
    tick()
    return () => { alive = false; clearTimeout(timer) }
  }, [runId]) // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <div className="form-error">{error} <Link to="/app">← к объектам</Link></div>
  if (!b) return <p className="sub">Загрузка…</p>
  const busy = !run || run.status === 'queued' || run.status === 'running'

  const downloadPdf = async () => {
    if (!run) return
    // окно открываем сразу, в момент нажатия: после await телефонный браузер считает его всплывающим и блокирует
    const w = window.open('', '_blank')
    try {
      const blob = await api.report(run.id)
      const url = URL.createObjectURL(blob)
      if (w) w.location.href = url; else download(blob, `archvision-${b.id}-v${run.version}.pdf`)
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (e) { w?.close(); flash((e as Error).message) }
  }
  const toggleFav = async () => { await api.favorite(b.id, !b.favorite); setB({ ...b, favorite: !b.favorite }) }
  const rerun = async () => {
    try { const r = await api.rerun(b.id); await loadBuilding(); setRunId(r.run_id); flash('Запущен повторный прогон') }
    catch (e) { flash((e as Error).message) }
  }
  const remove = async () => {
    if (!confirm('Удалить объект вместе со всеми версиями анализа? Это нельзя отменить.')) return
    await api.deleteBuilding(b.id); nav('/app')
  }

  return (
    <>
      <div className="glass studio-head fade-in">
        <div>
          <span className="eyebrow">Студия анализа объекта</span>
          <h2>{b.title} <button className="star-btn" onClick={toggleFav} title="Избранное" aria-pressed={b.favorite}>{b.favorite ? '★' : '☆'}</button></h2>
          <div className="sub">{b.lat != null ? `${b.lat.toFixed(5)}, ${b.lon!.toFixed(5)} · ${b.location_source === 'exif' ? 'EXIF GPS' : 'указано вручную'}` : 'Без координат'}</div>
        </div>
        <div className="studio-meta">
          <select className="ver" value={runId ?? ''} onChange={e => setRunId(Number(e.target.value))}>
            {[...b.runs].reverse().map(r => <option key={r.id} value={r.id}>Версия v{r.version} · {TRIGGERS[r.trigger] ?? r.trigger}</option>)}
          </select>
          <div className="big-conf"><Ring value={run?.status === 'done' ? run.overall_confidence : null} />
            <div style={{ fontSize: 12, lineHeight: 1.4 }}><b>Достоверность</b><br /><span style={{ color: 'var(--muted)' }}>{busy ? 'анализ…' : `прогона v${run?.version}`}</span></div></div>
          <button className="pill dark" onClick={downloadPdf} disabled={busy}>PDF-сводка</button>
        </div>
      </div>

      <nav className="tabs fade-in">
        {TABS.map(([k, n]) => <a key={k} href="#" className={k === tab ? 'is-active' : ''} onClick={e => { e.preventDefault(); setTab(k) }}>{n}</a>)}
      </nav>

      {busy && <div className="glass card"><h3>Анализ выполняется…</h3>
        <p className="sub">Модули: {run?.modules.map(m => `${m.module} ${MODULE_STATUS[m.status] ?? m.status}`).join(' · ') || 'в очереди'}</p></div>}
      {run?.status === 'failed' && <div className="form-error">Прогон завершился ошибкой: {run.error}</div>}

      {run?.status === 'done' && tab === 'overview' && <Overview b={b} run={run} onClaim={setOpenClaim}
        canAssert={user?.role === 'architect'} onAsserted={async (rid) => { await loadBuilding(); setRunId(rid); flash('Создана новая версия — пересчёт') }} />}
      {run?.status === 'done' && tab === 'evidence' && <EvidenceTab run={run} onClaim={setOpenClaim} sources={meta?.sources} />}
      {run?.status === 'done' && tab === 'seismic' && <SeismicTab run={run} />}
      {tab === 'versions' && <VersionsTab b={b} onOpen={(rid) => { setRunId(rid); setTab('overview') }} />}

      <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
        <button className="pill dark" onClick={rerun} disabled={busy}>Повторить прогон</button>
        <button className="pill dark" onClick={remove}>Удалить объект</button>
      </div>

      <ClaimDrawer claim={openClaim} onClose={() => setOpenClaim(null)} sources={meta?.sources} />
      <div className={`toast ${toast ? 'show' : ''}`}>{toast}</div>
    </>
  )
}

function ClaimsTable({ claims, onClaim }: { claims: Claim[]; onClaim: (c: Claim) => void }) {
  return (
    <table className="claims"><thead><tr><th>Атрибут</th><th>Значение</th><th>Достоверность</th><th>Статус</th><th>Источники</th></tr></thead>
      <tbody>{claims.map(c => (
        <tr key={c.id} className="clickable" onClick={() => onClaim(c)}>
          <td style={{ color: 'var(--muted)' }}>{c.label}</td>
          <td className="val">{c.value_label}{c.alternatives.length > 0 && c.status === 'conflict' ? ` · ${c.alternatives.map(a => a.value_label).join(' · ')}` : ''}</td>
          <td style={{ width: 170 }}><ConfBar value={c.confidence} /></td>
          <td><StatusChip status={c.status} /></td>
          <td><div className="srcs">{[...new Set(c.evidence.map(e => e.source_kind))].map(s => <span key={s} className="chip src">{s}</span>)}</div></td>
        </tr>))}
      </tbody></table>
  )
}

function Overview({ b, run, onClaim, canAssert, onAsserted }: {
  b: Building; run: RunFull; onClaim: (c: Claim) => void; canAssert: boolean; onAsserted: (runId: number) => void
}) {
  const counts = useMemo(() => {
    const c: Record<string, number> = {}
    run.claims.forEach(x => { c[x.status] = (c[x.status] || 0) + 1 })
    return c
  }, [run])
  const { meta } = useAuth()
  const conflicts = run.claims.filter(c => c.status === 'conflict')
  const weakest = run.weakest_attribute ? meta?.attributes[run.weakest_attribute]?.label : null
  return (
    <div className="fade-in" style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="grid g-main">
        <div className="photo"><AuthedImage mediaId={b.photo_id} alt={b.title} /></div>
        <div className="glass card">
          <h3>Конвейер прогона v{run.version}</h3>
          <div className="pipeline">
            {run.modules.map(m => (
              <div key={m.module} className={`pnode ${m.status === 'done' || m.status === 'cached' ? 'done' : 'skip'}`} title={m.note ?? ''}>
                <b>{m.module}</b>{MODULE_NAMES[m.module] ?? m.module}
                <div className="st"><span className="dot" style={m.status === 'failed' ? { background: 'var(--bad)' } : undefined} />{MODULE_STATUS[m.status] ?? m.status}</div>
              </div>))}
          </div>
          <div style={{ display: 'flex', gap: 8, marginTop: 18, flexWrap: 'wrap' }}>
            <span className="chip fact">{counts.fact || 0} факт.</span><span className="chip verified">{counts.verified || 0} провер.</span>
            <span className="chip hyp">{counts.hypothesis || 0} гипотез</span><span className="chip conflict">{counts.conflict || 0} конфл.</span>
          </div>
          {run.modules.filter(m => m.note).map(m => <p key={m.module} className="sub" style={{ margin: '10px 0 0' }}><b>{m.module}:</b> {m.note}</p>)}
        </div>
      </div>

      {(run.overall_confidence ?? 0) < 0.6 && weakest && (
        <div className="boost"><span className="round-ic">{Icon.up}</span>
          <p>Достоверность ниже 0.6. Наибольший вклад в неопределённость — <b>{weakest}</b>.
            {canAssert ? ' Укажите значение ниже, если оно известно из проекта или обследования.' : ' Архитектор может указать значение вручную; также помогает фото с GPS.'}</p></div>
      )}

      {conflicts.map(c => (
        <div key={c.id} className="conflict-box"><b>Конфликт источников: {c.label}</b>
          <div className="conflict-opts">
            {[{ value_label: c.value_label, confidence: c.confidence }, ...c.alternatives].slice(0, 4).map((o, i) =>
              <div key={i}><b>{o.value_label}</b>{o.confidence != null ? `conf ${o.confidence.toFixed(2)}` : ''}</div>)}
          </div>
          <span className="sub">{c.explanation} Система не выбирает значение сама.</span>
        </div>))}

      <div className="glass card"><h3>Утверждения</h3>
        {run.claims.length ? <ClaimsTable claims={run.claims} onClaim={onClaim} /> : <p className="sub">Нет утверждений: ни один источник не дал данных.</p>}</div>

      {canAssert && <AssertForm buildingId={b.id} onDone={onAsserted} />}
      {b.assertions && b.assertions.length > 0 && (
        <div className="glass card"><h3>Ручные утверждения</h3>
          {b.assertions.map(a => <div key={a.id} className="match"><span>{a.label}: <b>{a.value_label}</b></span><span className="sub">{a.comment}</span><span className="chip src">{fmtDate(a.created_at)}</span></div>)}
        </div>)}
    </div>
  )
}

function AssertForm({ buildingId, onDone }: { buildingId: number; onDone: (runId: number) => void }) {
  const { meta } = useAuth()
  const editable = Object.entries(meta?.attributes ?? {}).filter(([k]) => !['location', 'seismic_intensity'].includes(k))
  const [attr, setAttr] = useState('structural_system')
  const [value, setValue] = useState('')
  const [comment, setComment] = useState('')
  const [err, setErr] = useState('')
  const spec = meta?.attributes[attr]
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!value) { setErr('Укажите значение'); return }
    try { const r = await api.assert(buildingId, { attribute: attr, value, comment }); setValue(''); setComment(''); setErr(''); onDone(r.run_id) }
    catch (ex) { setErr((ex as Error).message) }
  }
  return (
    <form className="glass card form" onSubmit={submit}>
      <h3>Добавить своё утверждение</h3>
      <p className="sub" style={{ margin: 0 }}>Сохранится как свидетельство «user_asserted» (вес 0.6) и войдёт в новую версию анализа. Старая версия не меняется.</p>
      <div className="grid g-3" style={{ gap: 12 }}>
        <label>Атрибут<select value={attr} onChange={e => { setAttr(e.target.value); setValue('') }}>
          {editable.map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}</select></label>
        <label>Значение{spec?.options
          ? <select value={value} onChange={e => setValue(e.target.value)}><option value="">— выберите —</option>
            {Object.entries(spec.options).filter(([k]) => k !== 'unknown').map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
          : <input value={value} onChange={e => setValue(e.target.value)} inputMode={spec?.kind === 'number' ? 'numeric' : 'text'} />}</label>
        <label>Основание<input value={comment} onChange={e => setComment(e.target.value)} placeholder="напр. по проекту 1987 г." /></label>
      </div>
      {err && <div className="form-error">{err}</div>}
      <button className="btn" type="submit" style={{ width: 'fit-content' }}>Сохранить и пересчитать <span className="btn-ic">{Icon.arrow}</span></button>
    </form>
  )
}

function EvidenceTab({ run, onClaim, sources }: { run: RunFull; onClaim: (c: Claim) => void; sources?: Record<string, { title: string; reliability: number }> }) {
  return (
    <div className="glass card fade-in" style={{ overflow: 'auto' }}><h3>Доказательная база</h3>
      <table className="claims"><thead><tr><th>Утверждение</th><th>Источник</th><th>Значение</th><th>r источника</th><th>p модуля</th><th>w = r·p</th><th>Основание</th></tr></thead>
        <tbody>{run.claims.flatMap(c => c.evidence.map((e, i) => (
          <tr key={e.id} className="clickable" onClick={() => onClaim(c)}>
            <td>{i === 0 ? <b>{c.label}</b> : ''}</td>
            <td><span className="chip src">{sources?.[e.source_kind]?.title ?? e.source_kind}</span></td>
            <td>{e.value_label}</td>
            <td>{(sources?.[e.source_kind]?.reliability ?? 0).toFixed(2)}</td>
            <td>{e.module_confidence.toFixed(2)}</td>
            <td><b>{e.weight.toFixed(2)}</b></td>
            <td className="sub">{e.excerpt}</td>
          </tr>)))}</tbody></table>
    </div>
  )
}

function SeismicTab({ run }: { run: RunFull }) {
  const r = run.risk
  if (!r) return null
  const H = [6, 7, 8, 9, 10], V = ['A', 'B', 'C', 'D', 'E']
  const vi: Record<string, number> = { A: 4, B: 3, C: 2, D: 1, E: 0 }
  const tierOf = (h: number, v: string) => { const s = h - 5 + vi[v]; return s <= 2 ? 'low' : s <= 4 ? 'moderate' : s <= 6 ? 'elevated' : 'high' }
  return (
    <div className="fade-in" style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="grid g-main">
        <div className="glass card"><h3>Опасность × уязвимость</h3>
          <div className="matrix"><div className="h">Класс V \ баллы</div>{H.map(h => <div key={h} className="h">{h}</div>)}
            {V.map(v => [<div key={v} className="h">{v}</div>, ...H.map(h => {
              const on = h === r.hazard.intensity && v === r.vulnerability_class
              return <div key={v + h} className={`c ${on ? 'on' : ''}`} style={{ background: TIER_COLOR[tierOf(h, v)] + (on ? '' : '55') }}>{on ? '●' : ''}</div>
            })])}
          </div>
          <p className="sub" style={{ marginTop: 16 }}>Без факторов нерегулярности. Итоговый балл: {r.hazard.score ?? '—'} (опасность − 5 + индекс уязвимости + факторы).</p>
        </div>
        <div className="dark-card"><span className="eyebrow" style={{ color: 'rgba(244,238,230,.55)' }}>Класс скрининга</span>
          <h3 style={{ fontFamily: 'var(--display)', fontSize: 38, margin: '12px 0 6px', color: TIER_COLOR[r.tier] }}>{r.tier_label}</h3>
          <p className="sub">{r.vulnerability_class ? `Класс уязвимости EMS-98: ${r.vulnerability_class} · достоверность входов ${r.confidence.toFixed(2)}` : 'Класс не выводится: не хватает данных.'}</p>
          {r.hazard.intensity != null && <p className="sub">Сейсмичность: {r.hazard.intensity} баллов · {r.hazard.place} · источник «{r.hazard.source}»{r.hazard.source === 'demo' ? ' (демо-таблица, не официальная карта)' : ''}</p>}
          <div className="disc-dark">Предварительный аналитический скрининг. Не является заключением инженерного обследования или экспертизы. Статус: <b>{r.status}</b>.</div>
        </div>
      </div>
      {(r.factors.length > 0 || r.missing.length > 0) && (
        <div className="glass card"><h3>Факторы и пробелы</h3>
          {r.factors.map(f => <div key={f.code} className="factor"><span className="sev" style={{ background: f.severity > 0 ? 'var(--accent)' : 'var(--ok)' }} title="Поправка к индексу уязвимости V">{f.severity > 0 ? '+' : '−'}{Math.abs(f.severity / 100).toFixed(2)}</span><span>{f.note}</span><span className="chip src">{f.attribute}</span></div>)}
          {r.missing.map(m => <div key={m} className="factor"><span className="sev" style={{ background: '#9b9187' }}>?</span><span>{m}</span><span /></div>)}
        </div>)}
    </div>
  )
}

function VersionsTab({ b, onOpen }: { b: Building; onOpen: (runId: number) => void }) {
  const done = b.runs.filter(r => r.status === 'done')
  const [pair, setPair] = useState<[number, number] | null>(done.length >= 2 ? [done[done.length - 2].id, done[done.length - 1].id] : null)
  const [diff, setDiff] = useState<Diff | null>(null)
  useEffect(() => { if (pair) api.diff(pair[0], pair[1]).then(setDiff).catch(() => setDiff(null)) }, [pair])
  return (
    <div className="grid g-2 fade-in">
      <div className="glass card"><h3>История прогонов</h3>
        {[...b.runs].reverse().map(r => (
          <div key={r.id} className="obj" style={{ gridTemplateColumns: '54px 1fr auto' }}>
            <Ring value={r.overall_confidence} size={48} />
            <div><b>v{r.version} · {TRIGGERS[r.trigger] ?? r.trigger}</b><span>{fmtDate(r.finished_at ?? r.started_at)} · {r.mode === 'deep' ? 'глубокий' : 'экспресс'} · {r.status}</span></div>
            <button className="pill dark" style={{ height: 34 }} onClick={() => onOpen(r.id)}>Открыть</button>
          </div>))}
      </div>
      <div className="glass card"><h3>Diff версий</h3>
        {done.length < 2 ? <p className="sub">Нужно минимум две завершённые версии. Новая версия появляется после ручного утверждения или повторного прогона.</p> : <>
          <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
            {[0, 1].map(i => <select key={i} className="ver" value={pair?.[i]} onChange={e => { const p = [...(pair ?? [0, 0])] as [number, number]; p[i] = Number(e.target.value); setPair(p) }}>
              {done.map(r => <option key={r.id} value={r.id}>v{r.version}</option>)}</select>)}
          </div>
          {diff && <>
            <p className="sub">Достоверность: {diff.from_confidence?.toFixed(2)} → <b>{diff.to_confidence?.toFixed(2)}</b></p>
            {diff.changes.length === 0 && <p className="sub">Изменений нет.</p>}
            {diff.changes.map(c => (
              <div key={c.attribute} className="match">
                <span>{c.label}</span>
                <span>{c.from ? `${c.from.value_label} (${c.from.confidence.toFixed(2)})` : '—'} → <span className={(c.to?.confidence ?? 0) >= (c.from?.confidence ?? 0) ? 'diff-up' : 'diff-down'}>
                  {c.to ? `${c.to.value_label} (${c.to.confidence.toFixed(2)})` : 'удалено'}</span></span>
                <span className="chip src">{c.new_sources.join(', ') || '—'}</span>
              </div>))}
          </>}
        </>}
      </div>
    </div>
  )
}

function ClaimDrawer({ claim, onClose, sources }: { claim: Claim | null; onClose: () => void; sources?: Record<string, { title: string; reliability: number }> }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [onClose])
  return (
    <aside className={`drawer glass ${claim ? 'open' : ''}`} aria-hidden={!claim}>
      {claim && <>
        <button className="close" onClick={onClose} aria-label="Закрыть">✕</button>
        <span className="eyebrow">Утверждение</span><h3>{claim.label}</h3>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', marginBottom: 18 }}><b style={{ fontSize: 18 }}>{claim.value_label}</b><StatusChip status={claim.status} /></div>
        <ConfBar value={claim.confidence} />
        <p className="sub" style={{ fontSize: 13 }}>{claim.explanation}</p>
        <div className="eyebrow" style={{ margin: '22px 0 10px' }}>Свидетельства</div>
        {claim.evidence.map(e => (
          <div key={e.id} className="ev-item"><b>{sources?.[e.source_kind]?.title ?? e.source_kind}</b> ({e.module}) → {e.value_label}
            {e.excerpt && <div className="sub" style={{ fontSize: 12 }}>{e.excerpt}</div>}
            <div className="w"><span>r {(sources?.[e.source_kind]?.reliability ?? 0).toFixed(2)} × p {e.module_confidence.toFixed(2)}</span><span>w = <b>{e.weight.toFixed(2)}</b></span></div>
          </div>))}
        {claim.alternatives.length > 0 && <>
          <div className="eyebrow" style={{ margin: '18px 0 10px' }}>Альтернативы</div>
          {claim.alternatives.map((a, i) => <div key={i} className="match"><span>{a.value_label}</span><span>{a.confidence != null ? a.confidence.toFixed(2) : ''}</span><span /></div>)}
        </>}
      </>}
    </aside>
  )
}
