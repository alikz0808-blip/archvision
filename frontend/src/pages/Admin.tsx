import { thumb } from '../thumb'
import { useEffect, useState, type FormEvent } from 'react'
import { Link, NavLink, Navigate, Outlet, useNavigate, useParams } from 'react-router-dom'
import { api, can, download, type AdminObject, type AdminObjectRow, type AdminUser, type AuditRow, type Role, type SuggestionRow, type Vocab, type Zone } from '../api'
import { useAuth } from '../auth'
import { Modal, useToast } from '../components/kit'
import { fmtDate } from '../components/ui'
import { loadEntity, searchWikidata, type ImportDraft, type WdHit } from '../wikidata'

const ACTION_RU: Record<string, string> = {
  create: 'создал', update: 'изменил', delete: 'удалил', publish: 'опубликовал', unpublish: 'снял с публикации',
  add_photo: 'добавил фото', delete_photo: 'удалил фото', main_photo: 'сменил главное фото', site_plan: 'обновил генплан',
  suggest: 'предложил правку', approved: 'одобрил правку', rejected: 'отклонил правку', set_role: 'сменил роль',
  train: 'обучил модель', activate: 'активировал модель',
}

export function AdminLayout() {
  const { user, ready } = useAuth()
  const [pending, setPending] = useState(0)
  useEffect(() => { if (can(user, 'moderate')) api.adminSuggestions().then(s => setPending(s.length)).catch(() => {}) }, [user])
  if (!ready) return null
  if (!can(user, 'catalog_edit')) return <Navigate to="/login" replace />
  const tab = ({ isActive }: { isActive: boolean }) => (isActive ? 'active' : '')
  return (
    <section style={{ padding: '32px 0 64px' }}>
      <div className="wrap">
        <div className="view-title" style={{ marginBottom: 20 }}><div><span className="eyebrow">Админка · {user?.role_label}</span><h1>Управление <span className="script">базой</span></h1></div></div>
        <nav className="admin-tabs">
          <NavLink end to="/admin" className={tab}>Обзор</NavLink>
          <NavLink to="/admin/objects" className={tab}>Объекты</NavLink>
          <NavLink to="/admin/import" className={tab}>Добавить объект</NavLink>
          <NavLink to="/admin/moderation" className={tab}>Модерация{pending > 0 && <span className="badge">{pending}</span>}</NavLink>
          <NavLink to="/admin/zones" className={tab}>Сейсмозоны</NavLink>
          <NavLink to="/admin/audit" className={tab}>Журнал</NavLink>
          {can(user, 'users_manage') && <NavLink to="/admin/users" className={tab}>Пользователи</NavLink>}
          <Link to="/ai">ML-модель ↗</Link>
        </nav>
        <Outlet />
      </div>
    </section>
  )
}

export function AdminOverview() {
  const [o, setO] = useState<Awaited<ReturnType<typeof api.adminOverview>> | null>(null)
  const toast = useToast()
  useEffect(() => { api.adminOverview().then(setO) }, [])
  if (!o) return <span className="mono">Загрузка…</span>
  return (
    <>
      <div className="kpis">
        <div className="kpi"><b>{o.objects}</b><span className="label">объектов в базе</span></div>
        <div className="kpi"><b>{o.published}</b><span className="label">опубликовано</span></div>
        <div className="kpi"><b>{o.drafts}</b><span className="label">черновиков</span></div>
        <div className="kpi"><b>{o.pending_suggestions}</b><span className="label">правок ждут проверки</span></div>
        <div className="kpi"><b>{o.without_structure}</b><span className="label">без несущей системы (не идут в обучение)</span></div>
        <div className="kpi"><b>{o.without_photo}</b><span className="label">без фото</span></div>
        <div className="kpi"><b>{o.zones}</b><span className="label">сейсмозон</span></div>
        <div className="kpi"><b>{o.users}</b><span className="label">пользователей</span></div>
      </div>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 24 }}>
        <Link className="btn" to="/admin/import">+ Добавить объект</Link>
        <Link className="btn ghost" to="/admin/moderation">Проверить правки</Link>
        <button className="btn ghost" onClick={async () => { download(new Blob([JSON.stringify(await api.adminExport(), null, 1)], { type: 'application/json' }), 'archvision-catalog.json'); toast('Экспорт готов') }}>Экспорт базы (JSON)</button>
        <a className="btn ghost" href="/docs" target="_blank" rel="noreferrer">Документация API ↗</a>
      </div>
    </>
  )
}

export function AdminObjects() {
  const [rows, setRows] = useState<AdminObjectRow[] | null>(null)
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const toast = useToast()
  const load = () => api.adminObjects().then(setRows)
  useEffect(() => { load() }, [])
  const list = (rows ?? []).filter(r => (!q || r.name_ru.toLowerCase().includes(q.toLowerCase())) && (!status || r.status === status))
  const act = async (fn: () => Promise<unknown>, msg: string) => { try { await fn(); toast(msg); load() } catch (e) { toast((e as Error).message) } }
  return (
    <>
      <div className="toolbar form">
        <div style={{ display: 'flex', gap: 10 }}>
          <input placeholder="Поиск по названию" value={q} onChange={e => setQ(e.target.value)} style={{ width: 260 }} />
          <select value={status} onChange={e => setStatus(e.target.value)}><option value="">Все</option><option value="published">Опубликованные</option><option value="draft">Черновики</option></select>
        </div>
        <span className="mono">{list.length} из {rows?.length ?? '…'}</span>
      </div>
      <table className="data">
        <thead><tr><th /><th>Объект</th><th>Год</th><th>Конструкция</th><th>Данные</th><th>Статус</th><th>Изменён</th><th /></tr></thead>
        <tbody>{list.map(r => <tr key={r.id}>
          <td>{r.photo ? <img src={thumb(r.photo, 500)} alt="" /> : <div style={{ width: 56, height: 40, background: 'var(--paper-2)' }} />}</td>
          <td><Link to={`/admin/objects/${r.id}`}><b>{r.name_ru}</b></Link><div className="sub">{[r.city, r.country].filter(Boolean).join(', ')} {r.qid && <span className="mono">· {r.qid}</span>}</div></td>
          <td>{r.year ?? '—'}</td>
          <td>{r.structural_system ?? <span className="bad-mark">не указана</span>}</td>
          <td className="sub">фото {r.photos}{r.has_plan ? ' · план' : ''} · OSM {r.site_features}{r.pending_suggestions > 0 && <span className="badge">{r.pending_suggestions}</span>}</td>
          <td><span className="status-dot" style={{ background: r.status === 'published' ? 'var(--ok)' : 'var(--warn)' }} />{r.status === 'published' ? 'опубликован' : 'черновик'}</td>
          <td className="sub">{fmtDate(r.updated_at)}</td>
          <td><div className="row-actions">
            <Link className="pill" to={`/admin/objects/${r.id}`}>Редактировать</Link>
            {r.status === 'published'
              ? <button className="pill" onClick={() => act(() => api.adminStatus(r.id, 'draft'), 'Снято с публикации')}>Скрыть</button>
              : <button className="pill" onClick={() => act(() => api.adminStatus(r.id, 'published'), 'Опубликовано')}>Опубликовать</button>}
            <Link className="pill" to={`/examples/${r.slug}`}>Открыть</Link>
            <button className="pill" onClick={() => confirm(`Удалить «${r.name_ru}» навсегда?`) && act(() => api.adminDelete(r.id), 'Объект удалён')}>Удалить</button>
          </div></td></tr>)}</tbody>
      </table>
    </>
  )
}

const listToText = (xs: string[]) => xs.join(', ')

export function AdminEdit() {
  const { id = '0' } = useParams()
  const [o, setO] = useState<AdminObject | null>(null)
  const [f, setF] = useState<Record<string, string>>({})
  const [vocab, setVocab] = useState<Vocab | null>(null)
  const [photo, setPhoto] = useState(false)
  const [busy, setBusy] = useState('')
  const toast = useToast()
  const load = async () => {
    const x = await api.adminObject(Number(id))
    setO(x)
    setF({
      name_ru: x.name_ru, name_full_ru: x.name_full_ru ?? '', name_en: x.name_en ?? '', city: x.city ?? '', country: x.country ?? '',
      lat: String(x.lat), lon: String(x.lon), year: x.year?.toString() ?? '', height_m: x.height_m?.toString() ?? '', floors: x.floors?.toString() ?? '',
      structural_system: x.structural_system ?? '', structural_note: x.structural_note ?? '', building_type: x.building_type ?? '',
      architects: listToText(x.architects), styles: listToText(x.styles), materials: listToText(x.materials), heritage: listToText(x.heritage),
      notes: x.notes.join('; '), extract_ru: x.extract_ru ?? '', wiki_ru: x.wiki_ru ?? '',
    })
  }
  useEffect(() => { load(); api.vocab().then(setVocab) }, [id]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!o) return <span className="mono">Загрузка…</span>
  const original: Record<string, string> = {
    name_ru: o.name_ru, name_full_ru: o.name_full_ru ?? '', name_en: o.name_en ?? '', city: o.city ?? '', country: o.country ?? '',
    lat: String(o.lat), lon: String(o.lon), year: o.year?.toString() ?? '', height_m: o.height_m?.toString() ?? '', floors: o.floors?.toString() ?? '',
    structural_system: o.structural_system ?? '', structural_note: o.structural_note ?? '', building_type: o.building_type ?? '',
    architects: listToText(o.architects), styles: listToText(o.styles), materials: listToText(o.materials), heritage: listToText(o.heritage),
    notes: o.notes.join('; '), extract_ru: o.extract_ru ?? '', wiki_ru: o.wiki_ru ?? '',
  }
  const changed = Object.keys(f).filter(k => f[k] !== original[k])
  const save = async (e: FormEvent) => {
    e.preventDefault()
    if (!changed.length) { toast('Изменений нет'); return }
    try {
      const r = await api.adminUpdate(o.id, Object.fromEntries(changed.map(k => [k, f[k]])))
      toast(`Сохранено полей: ${r.fields.length}`); load()
    } catch (ex) { toast((ex as Error).message) }
  }
  const input = (k: string, label: string, type = 'text') => (
    <label key={k}>{label} {o.field_sources[k] && <span className="src-tag">· {o.field_sources[k] === 'wikidata' ? 'из Wikidata' : 'вручную'}</span>}
      <input type={type} step="any" value={f[k] ?? ''} onChange={e => setF({ ...f, [k]: e.target.value })} style={changed.includes(k) ? { outline: '2px solid var(--accent)' } : undefined} /></label>)
  return (
    <div className="two-1">
      <form className="form" onSubmit={save}>
        <div className="toolbar"><h2 style={{ fontSize: 30 }}>{o.name_ru}</h2>
          <div className="row-actions"><Link className="pill" to={`/examples/${o.slug}`}>Открыть на сайте</Link>
            <button type="button" className="pill" onClick={async () => { await api.adminStatus(o.id, o.status === 'published' ? 'draft' : 'published'); toast('Статус изменён'); load() }}>
              {o.status === 'published' ? 'Снять с публикации' : 'Опубликовать'}</button></div></div>
        <div className="form-grid">
          {input('name_ru', 'Название')}{input('name_en', 'Название (англ.)')}
          <div className="full">{input('name_full_ru', 'Полное название')}</div>
          {input('city', 'Город')}{input('country', 'Страна')}
          {input('lat', 'Широта', 'number')}{input('lon', 'Долгота', 'number')}
          {input('year', 'Год', 'number')}{input('height_m', 'Высота, м', 'number')}
          {input('floors', 'Этажность', 'number')}
          <label>Тип здания<select value={f.building_type} onChange={e => setF({ ...f, building_type: e.target.value })}><option value="">—</option>
            {vocab && Object.entries(vocab.building_types).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label>Несущая система (метка для обучения модели)<select value={f.structural_system} onChange={e => setF({ ...f, structural_system: e.target.value })}
            style={changed.includes('structural_system') ? { outline: '2px solid var(--accent)' } : undefined}><option value="">— не указана —</option>
            {vocab && Object.entries(vocab.structural_systems).filter(([k]) => k !== 'unknown').map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          {input('structural_note', 'Обоснование несущей системы')}
          <div className="full">{input('architects', 'Архитекторы (через запятую)')}</div>
          {input('styles', 'Стили (через запятую)')}{input('materials', 'Материалы (через запятую)')}
          <div className="full">{input('heritage', 'Охранный статус (через запятую)')}</div>
          <label className="full">Описание<textarea value={f.extract_ru} onChange={e => setF({ ...f, extract_ru: e.target.value })} /></label>
          <label className="full">Заметки (через «;»)<textarea value={f.notes} onChange={e => setF({ ...f, notes: e.target.value })} /></label>
          <div className="full">{input('wiki_ru', 'Ссылка на Википедию')}</div>
        </div>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
          <button className="btn" type="submit" disabled={!changed.length}>Сохранить{changed.length ? ` (${changed.length})` : ''}</button>
          {changed.length > 0 && <button type="button" className="pill" onClick={load}>Отменить</button>}
          <span className="sub">Поля, изменённые вручную, получают источник «редакционная справка» (вес 0.7).</span>
        </div>
      </form>
      <div style={{ display: 'grid', gap: 24, alignContent: 'start' }}>
        <div className="panel"><h3>Фото и план</h3>
          {o.photos.map(p => <div key={p.id} className="match" style={{ gridTemplateColumns: '72px 1fr auto' }}>
            <img src={thumb(p.url, 500)} alt="" style={{ width: 72, height: 54, objectFit: 'cover' }} />
            <span className="sub">{p.kind === 'plan' ? 'ПЛАН · ' : p.position === 0 ? 'ГЛАВНОЕ · ' : ''}{p.author ?? '—'} · {p.license ?? '—'}</span>
            <span className="row-actions">
              {p.kind === 'photo' && p.position !== 0 && <button className="pill" onClick={async () => { await api.adminMainPhoto(p.id); load() }}>Главное</button>}
              <button className="pill" onClick={async () => { if (confirm('Удалить фото?')) { await api.adminDeletePhoto(p.id); load() } }}>✕</button></span></div>)}
          <button className="btn ghost" style={{ marginTop: 12 }} onClick={() => setPhoto(true)}>+ Добавить фото или план</button>
        </div>
        <div className="panel"><h3>Генплан</h3>
          <p className="sub">Объектов OSM: <b>{o.site.features}</b>{o.site.retrieved ? ` · снимок ${o.site.retrieved}` : ' · не загружен'}</p>
          <button className="btn ghost" disabled={!!busy} onClick={async () => {
            setBusy('site')
            try { const r = await api.adminSite(o.id); toast(`Генплан обновлён: ${r.features} объектов`); load() } catch (e) { toast((e as Error).message) } finally { setBusy('') }
          }}>{busy === 'site' ? 'Загрузка из OSM…' : 'Обновить генплан из OpenStreetMap'}</button>
        </div>
        <div className="panel"><h3>Происхождение данных</h3>
          {Object.entries(o.field_sources).map(([k, v]) => <div key={k} className="match" style={{ gridTemplateColumns: '1fr auto' }}><span>{k}</span><span className="chip src">{v === 'wikidata' ? 'Wikidata' : 'вручную'}</span></div>)}
        </div>
      </div>
      <PhotoModal open={photo} onClose={() => setPhoto(false)} onSave={async b => { await api.adminAddPhoto(o.id, b); setPhoto(false); toast('Фото добавлено'); load() }} />
    </div>
  )
}

function PhotoModal({ open, onClose, onSave }: { open: boolean; onClose: () => void; onSave: (b: Record<string, unknown>) => Promise<void> }) {
  const [f, setF] = useState({ kind: 'photo', url: '', page: '', author: '', license: '' })
  const [err, setErr] = useState('')
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  return (
    <Modal open={open} onClose={onClose} title="Добавить изображение">
      <form className="form" onSubmit={async e => { e.preventDefault(); try { await onSave(f); setErr('') } catch (ex) { setErr((ex as Error).message) } }}>
        <label>Тип<select value={f.kind} onChange={set('kind')}><option value="photo">Фото</option><option value="plan">План / чертёж</option></select></label>
        <label>Прямая ссылка на изображение (https://)<input required value={f.url} onChange={set('url')} placeholder="https://upload.wikimedia.org/…" /></label>
        <label>Страница источника<input value={f.page} onChange={set('page')} placeholder="https://commons.wikimedia.org/wiki/File:…" /></label>
        <label>Автор<input value={f.author} onChange={set('author')} /></label>
        <label>Лицензия<input value={f.license} onChange={set('license')} placeholder="CC BY-SA 4.0" /></label>
        <p className="sub" style={{ margin: 0 }}>Используйте изображения со свободной лицензией и обязательно указывайте автора.</p>
        {err && <div className="form-error">{err}</div>}
        <button className="btn" type="submit">Добавить</button>
      </form>
    </Modal>
  )
}

export function AdminImport() {
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<WdHit[]>([])
  const [d, setD] = useState<ImportDraft | null>(null)
  const [loading, setLoading] = useState('')
  const [vocab, setVocab] = useState<Vocab | null>(null)
  const [extra, setExtra] = useState({ structural_system: '', structural_note: '', building_type: '', status: 'published' })
  const [err, setErr] = useState('')
  const toast = useToast()
  const nav = useNavigate()
  useEffect(() => { api.vocab().then(setVocab) }, [])
  useEffect(() => {
    const t = setTimeout(() => { searchWikidata(q).then(setHits).catch(() => setHits([])) }, 300)
    return () => clearTimeout(t)
  }, [q])
  const pick = async (h: WdHit) => {
    setLoading(h.id); setErr('')
    try { setD(await loadEntity(h.id)); setHits([]) } catch (e) { setErr(`Wikidata: ${(e as Error).message}`) } finally { setLoading('') }
  }
  const create = async () => {
    if (!d?.coords) { setErr('У объекта нет координат в Wikidata — добавьте их вручную после создания'); return }
    setLoading('create')
    try {
      const r = await api.adminCreate({ ...d, ...extra, structural_system: extra.structural_system || null, building_type: extra.building_type || null,
        structural_note: extra.structural_note || null, fetch_site_plan: true })
      toast(`Объект создан${r.site ? ` · ${r.site}` : ''}`); nav(`/admin/objects/${r.id}`)
    } catch (e) { setErr((e as Error).message) } finally { setLoading('') }
  }
  return (
    <div className="two">
      <div className="form">
        <h2 style={{ fontSize: 28 }}>Импорт из Wikidata</h2>
        <p className="sub" style={{ margin: 0 }}>Найдите объект — система заполнит архитекторов, год, стиль, высоту, материалы, описание из Википедии, фото и план с Commons. Генплан загрузится из OpenStreetMap при сохранении.</p>
        <label>Название объекта<input value={q} onChange={e => setQ(e.target.value)} placeholder="Например: Эйфелева башня" autoFocus /></label>
        {hits.length > 0 && <div className="panel" style={{ padding: 6 }}>{hits.map(h =>
          <button key={h.id} className="dropdown-menu-item" style={{ display: 'block', width: '100%', textAlign: 'left', border: 0, background: 'transparent', padding: '8px 10px' }} onClick={() => pick(h)}>
            <b>{h.label}</b> <span className="mono">{h.id}</span><div className="sub">{h.description}</div>{loading === h.id && <span className="mono">загрузка…</span>}</button>)}</div>}
        {err && <div className="form-error">{err}</div>}
        <ManualCreate />
      </div>
      <div>
        {d && <div className="panel form">
          <h3>{d.name_ru} <span className="mono">{d.qid}</span></h3>
          {d.photos[0] && <img src={thumb(d.photos[0].url, 500)} alt="" style={{ width: '100%', maxHeight: 260, objectFit: 'cover' }} />}
          <table className="data"><tbody>
            {([['Город', d.city], ['Страна', d.country], ['Координаты', d.coords ? `${d.coords.lat.toFixed(5)}, ${d.coords.lon.toFixed(5)}` : 'нет'],
              ['Год', d.year], ['Высота', d.height_m], ['Этажей', d.floors], ['Архитекторы', d.architects.join(', ')], ['Стили', d.styles.join(', ')],
              ['Материалы', d.materials.join(', ')], ['Тип', d.instance_of.join(', ')], ['Фото', `${d.photos.length} шт.`], ['План', d.plan ? 'есть' : 'нет']] as [string, unknown][])
              .map(([k, v]) => <tr key={k}><td className="mono" style={{ width: 120 }}>{k}</td><td>{v === null || v === '' ? '—' : String(v)}</td></tr>)}
          </tbody></table>
          <label>Несущая система (для обучения модели)<select value={extra.structural_system} onChange={e => setExtra({ ...extra, structural_system: e.target.value })}>
            <option value="">— не указана —</option>{vocab && Object.entries(vocab.structural_systems).filter(([k]) => k !== 'unknown').map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label>Обоснование<input value={extra.structural_note} onChange={e => setExtra({ ...extra, structural_note: e.target.value })} placeholder="источник: статья, книга, обмер…" /></label>
          <label>Тип здания<select value={extra.building_type} onChange={e => setExtra({ ...extra, building_type: e.target.value })}><option value="">—</option>
            {vocab && Object.entries(vocab.building_types).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <label>Статус<select value={extra.status} onChange={e => setExtra({ ...extra, status: e.target.value })}><option value="published">Опубликовать сразу</option><option value="draft">Сохранить черновиком</option></select></label>
          <button className="btn" disabled={loading === 'create'} onClick={create}>{loading === 'create' ? 'Сохранение и загрузка генплана…' : 'Добавить в каталог'}</button>
        </div>}
      </div>
    </div>
  )
}

function ManualCreate() {
  const [open, setOpen] = useState(false)
  const [f, setF] = useState({ name_ru: '', city: '', country: '', lat: '', lon: '', year: '' })
  const [err, setErr] = useState('')
  const nav = useNavigate()
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  return (
    <>
      <button type="button" className="btn ghost" onClick={() => setOpen(true)}>Создать вручную (без Wikidata)</button>
      <Modal open={open} onClose={() => setOpen(false)} title="Новый объект">
        <form className="form" onSubmit={async e => {
          e.preventDefault()
          try {
            const r = await api.adminCreate({ name_ru: f.name_ru, city: f.city || null, country: f.country || null, coords: { lat: Number(f.lat), lon: Number(f.lon) },
              year: f.year ? Number(f.year) : null, status: 'draft', fetch_site_plan: true })
            nav(`/admin/objects/${r.id}`)
          } catch (ex) { setErr((ex as Error).message) }
        }}>
          <label>Название<input required value={f.name_ru} onChange={set('name_ru')} /></label>
          <div className="form-grid"><label>Город<input value={f.city} onChange={set('city')} /></label><label>Страна<input value={f.country} onChange={set('country')} /></label>
            <label>Широта<input required type="number" step="any" value={f.lat} onChange={set('lat')} /></label><label>Долгота<input required type="number" step="any" value={f.lon} onChange={set('lon')} /></label>
            <label>Год<input type="number" value={f.year} onChange={set('year')} /></label></div>
          {err && <div className="form-error">{err}</div>}
          <button className="btn" type="submit">Создать черновик</button>
        </form>
      </Modal>
    </>
  )
}

export function AdminModeration() {
  const [status, setStatus] = useState('pending')
  const [rows, setRows] = useState<SuggestionRow[] | null>(null)
  const toast = useToast()
  const load = () => api.adminSuggestions(status).then(setRows)
  useEffect(() => { load() }, [status]) // eslint-disable-line react-hooks/exhaustive-deps
  const show = (v: unknown) => (Array.isArray(v) ? v.join(', ') : v === null || v === undefined || v === '' ? '—' : String(v))
  return (
    <>
      <div className="toolbar"><div className="chips">{[['pending', 'Ждут проверки'], ['approved', 'Одобренные'], ['rejected', 'Отклонённые']].map(([k, l]) =>
        <button key={k} className={`chip-btn ${status === k ? 'on' : ''}`} onClick={() => setStatus(k)}>{l}</button>)}</div></div>
      {rows?.length === 0 && <p className="sub">Пусто.</p>}
      <table className="data"><thead><tr><th>Объект</th><th>Поле</th><th>Сейчас</th><th>Предложено</th><th>Автор и обоснование</th><th /></tr></thead>
        <tbody>{rows?.map(s => <tr key={s.id}>
          <td><Link to={`/examples/${s.slug}`}>{s.object}</Link></td><td className="mono">{s.field}</td>
          <td className="sub">{show(s.current)}</td><td><b>{show(s.value)}</b></td>
          <td className="sub">{s.author} ({s.author_role}) · {fmtDate(s.created_at)}<br />{s.comment || '—'}{s.review_comment && <><br />Ответ: {s.review_comment}</>}</td>
          <td>{s.status === 'pending' && <div className="row-actions">
            <button className="pill" onClick={async () => { await api.adminReview(s.id, 'approve', ''); toast('Правка применена'); load() }}>Одобрить</button>
            <button className="pill" onClick={async () => { const c = prompt('Причина отклонения') ?? ''; await api.adminReview(s.id, 'reject', c); toast('Отклонено'); load() }}>Отклонить</button>
          </div>}</td></tr>)}</tbody></table>
    </>
  )
}

export function AdminAudit() {
  const [rows, setRows] = useState<AuditRow[] | null>(null)
  const [actor, setActor] = useState('')
  useEffect(() => { api.adminAudit().then(setRows) }, [])
  const actors = [...new Set((rows ?? []).map(r => r.actor))]
  return (
    <>
      <div className="toolbar form"><select value={actor} onChange={e => setActor(e.target.value)} style={{ width: 240 }}><option value="">Все пользователи</option>{actors.map(a => <option key={a}>{a}</option>)}</select>
        <span className="mono">{rows?.length ?? '…'} записей</span></div>
      <table className="data"><thead><tr><th>Когда</th><th>Кто</th><th>Действие</th><th>Объект</th><th>Детали</th></tr></thead>
        <tbody>{rows?.filter(r => !actor || r.actor === actor).map(r => <tr key={r.id}>
          <td className="sub">{fmtDate(r.at)}</td><td>{r.actor}</td><td>{ACTION_RU[r.action] ?? r.action}</td>
          <td className="mono">{r.entity} #{r.entity_id}</td>
          <td className="sub" style={{ maxWidth: 420, wordBreak: 'break-word' }}>{Object.entries(r.payload).filter(([, v]) => v !== null).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(', ') : String(v)}`).join(' · ')}</td></tr>)}</tbody></table>
    </>
  )
}

export function AdminZones() {
  const [zones, setZones] = useState<Zone[]>([])
  const [f, setF] = useState({ place: '', lat: '', lon: '', radius_km: '20', intensity: '8', source_code: 'editor', note: '' })
  const [err, setErr] = useState('')
  const toast = useToast()
  const load = () => api.zones().then(setZones)
  useEffect(() => { load() }, [])
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  return (
    <div className="two-1">
      <div>
        <p className="sub">Опорные точки сейсмичности: объект, попадающий в радиус точки, получает сейсмичность площадки, и для него считается класс риска. Источник «demo» и «editor» имеет вес 0.5, официальная карта (например, «sp_rk_osr») — 0.9.</p>
        <table className="data"><thead><tr><th>Место</th><th>Баллы</th><th>Радиус</th><th>Источник</th><th /></tr></thead>
          <tbody>{zones.map(z => <tr key={z.id}><td>{z.place}<div className="sub mono">{z.lat.toFixed(3)}, {z.lon.toFixed(3)}</div></td><td><b>{z.intensity}</b></td><td>{z.radius_km} км</td>
            <td className="sub">{z.source_code} · вес {z.reliability}</td>
            <td><button className="pill" onClick={async () => { if (confirm(`Удалить зону «${z.place}»?`)) { await api.adminDeleteZone(z.id); toast('Зона удалена'); load() } }}>Удалить</button></td></tr>)}</tbody></table>
      </div>
      <form className="form panel" onSubmit={async e => {
        e.preventDefault()
        try { await api.adminAddZone({ ...f, lat: Number(f.lat), lon: Number(f.lon), radius_km: Number(f.radius_km), intensity: Number(f.intensity) }); toast('Зона добавлена'); setErr(''); load() }
        catch (ex) { setErr((ex as Error).message) }
      }}>
        <h3>Новая зона</h3>
        <label>Место<input required value={f.place} onChange={set('place')} placeholder="Стамбул" /></label>
        <div className="form-grid"><label>Широта<input required type="number" step="any" value={f.lat} onChange={set('lat')} /></label>
          <label>Долгота<input required type="number" step="any" value={f.lon} onChange={set('lon')} /></label>
          <label>Радиус, км<input required type="number" value={f.radius_km} onChange={set('radius_km')} /></label>
          <label>Баллы (5–12)<input required type="number" min={5} max={12} value={f.intensity} onChange={set('intensity')} /></label></div>
        <label>Источник<select value={f.source_code} onChange={set('source_code')}><option value="editor">Ввод редактора (вес 0.5)</option><option value="sp_rk_osr">Карта ОСР СП РК (вес 0.9)</option><option value="national_map">Национальная карта (вес 0.9)</option></select></label>
        <label>Примечание<input value={f.note} onChange={set('note')} placeholder="ссылка на документ" /></label>
        {err && <div className="form-error">{err}</div>}
        <button className="btn" type="submit">Добавить зону</button>
      </form>
    </div>
  )
}

export function AdminUsers() {
  const [rows, setRows] = useState<AdminUser[] | null>(null)
  const toast = useToast()
  const load = () => api.adminUsers().then(setRows)
  useEffect(() => { load() }, [])
  return (
    <table className="data"><thead><tr><th>Имя</th><th>Email</th><th>Зарегистрирован</th><th>Роль</th></tr></thead>
      <tbody>{rows?.map(u => <tr key={u.id}><td>{u.name}</td><td className="mono">{u.email}</td><td className="sub">{fmtDate(u.created_at)}</td>
        <td className="form"><select value={u.role} onChange={async e => {
          try { await api.adminSetRole(u.id, e.target.value as Role); toast(`Роль ${u.name} изменена`); load() } catch (ex) { toast((ex as Error).message) }
        }}><option value="student">Студент</option><option value="architect">Архитектор</option><option value="editor">Редактор</option><option value="admin">Администратор</option></select></td></tr>)}</tbody></table>
  )
}
