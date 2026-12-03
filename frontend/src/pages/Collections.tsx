import { thumb } from '../thumb'
import { useEffect, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, type CollectionT } from '../api'
import { useAuth } from '../auth'
import { Modal, useToast } from '../components/kit'

export function CollectionView() {
  const { id = '0' } = useParams()
  const { user } = useAuth()
  const [c, setC] = useState<CollectionT | null>(null)
  const [err, setErr] = useState('')
  const toast = useToast()
  const load = () => api.collection(Number(id)).then(setC).catch(e => setErr(e.message))
  useEffect(() => { load() }, [id]) // eslint-disable-line react-hooks/exhaustive-deps
  if (err) return <div className="wrap" style={{ padding: 48 }}><div className="form-error">{err}</div></div>
  if (!c) return <div className="wrap" style={{ padding: 48 }}><span className="mono">Загрузка…</span></div>
  const mine = user?.id === c.user_id
  return (
    <section className="section">
      <div className="wrap">
        <div className="sec-head"><span className="num">Коллекция · {c.count}</span><h2>{c.title}</h2>
          <p>{c.description || (c.is_public ? 'Публичная подборка — ссылкой можно поделиться.' : 'Личная подборка.')}</p></div>
        {mine && <div className="toolbar"><Link className="arrow-link" to="/app/collections">← Мои коллекции</Link>
          {c.is_public && <button className="pill" onClick={() => { navigator.clipboard?.writeText(location.href); toast('Ссылка скопирована') }}>Скопировать ссылку</button>}</div>}
        {c.items?.length === 0 && <p className="sub">В коллекции пока нет объектов. Добавляйте их кнопкой «В коллекцию» на странице объекта.</p>}
        <div className="cards">{c.items?.map(i => (
          <div key={i.slug} className="card-obj">
            <Link to={`/examples/${i.slug}`} className="img">{i.photo && <img src={thumb(i.photo, 500)} alt={i.name_ru} loading="lazy" />}</Link>
            <div className="meta"><span>{i.city}</span><span className="mono">{i.year ?? '—'}</span></div>
            <Link to={`/examples/${i.slug}`} style={{ textDecoration: 'none' }}><h3>{i.name_ru}</h3></Link>
            {mine && <div className="card-actions"><button className="pill" onClick={async () => { await api.removeFromCollection(c.id, i.slug); load() }}>Убрать</button></div>}
          </div>))}</div>
      </div>
    </section>
  )
}

export default function MyCollections() {
  const [list, setList] = useState<CollectionT[] | null>(null)
  const [edit, setEdit] = useState<CollectionT | 'new' | null>(null)
  const toast = useToast()
  const load = () => api.collections().then(setList)
  useEffect(() => { load() }, [])
  return (
    <>
      <div className="view-title"><div><span className="eyebrow">Кабинет</span><h1>Мои <span className="script">коллекции</span></h1></div>
        <button className="btn" onClick={() => setEdit('new')}>+ Новая коллекция</button></div>
      <p className="sub">Подборки объектов каталога: для курсовой, для сравнения аналогов, для доклада. Публичной коллекцией можно поделиться ссылкой.</p>
      {list?.length === 0 && <div className="glass card"><h3>Коллекций пока нет</h3><p className="sub">Создайте первую или добавьте объект кнопкой «В коллекцию» на странице объекта.</p></div>}
      <table className="data">
        <thead><tr><th>Название</th><th>Объектов</th><th>Доступ</th><th /></tr></thead>
        <tbody>{list?.map(c => <tr key={c.id}>
          <td><Link to={`/collections/${c.id}`}><b>{c.title}</b></Link><div className="sub">{c.description}</div></td>
          <td>{c.count}</td><td>{c.is_public ? 'публичная' : 'личная'}</td>
          <td><div className="row-actions">
            <Link className="pill" to={`/collections/${c.id}`}>Открыть</Link>
            <button className="pill" onClick={() => setEdit(c)}>Изменить</button>
            <button className="pill" onClick={async () => { if (confirm(`Удалить коллекцию «${c.title}»?`)) { await api.deleteCollection(c.id); toast('Коллекция удалена'); load() } }}>Удалить</button>
          </div></td></tr>)}</tbody>
      </table>
      <CollectionForm value={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); load() }} />
    </>
  )
}

export function MySuggestions() {
  const [rows, setRows] = useState<Awaited<ReturnType<typeof api.mySuggestions>> | null>(null)
  useEffect(() => { api.mySuggestions().then(setRows) }, [])
  const st: Record<string, string> = { pending: 'на проверке', approved: 'одобрена ✓', rejected: 'отклонена' }
  return (
    <>
      <div className="view-title"><div><span className="eyebrow">Кабинет</span><h1>Мои <span className="script">правки</span></h1></div></div>
      <p className="sub">Правки, которые вы предложили к объектам каталога. Их проверяет редактор.</p>
      {rows?.length === 0 && <div className="glass card"><h3>Правок пока нет</h3><p className="sub">Откройте объект каталога и нажмите «Предложить правку».</p></div>}
      <table className="data"><thead><tr><th>Объект</th><th>Поле</th><th>Значение</th><th>Статус</th><th>Ответ редактора</th></tr></thead>
        <tbody>{rows?.map(r => <tr key={r.id}><td><Link to={`/examples/${r.slug}`}>{r.object}</Link></td><td className="mono">{r.field}</td>
          <td>{Array.isArray(r.value) ? r.value.join(', ') : String(r.value)}</td>
          <td className={r.status === 'approved' ? 'ok-mark' : r.status === 'rejected' ? 'bad-mark' : ''}>{st[r.status] ?? r.status}</td>
          <td className="sub">{r.review_comment || '—'}</td></tr>)}</tbody></table>
    </>
  )
}

function CollectionForm({ value, onClose, onSaved }: { value: CollectionT | 'new' | null; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({ title: '', description: '', is_public: false })
  useEffect(() => {
    if (value && value !== 'new') setF({ title: value.title, description: value.description, is_public: value.is_public })
    else setF({ title: '', description: '', is_public: false })
  }, [value])
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (value === 'new') await api.createCollection(f); else if (value) await api.updateCollection(value.id, f)
    onSaved()
  }
  return (
    <Modal open={!!value} onClose={onClose} title={value === 'new' ? 'Новая коллекция' : 'Изменить коллекцию'}>
      <form className="form" onSubmit={submit}>
        <label>Название<input required value={f.title} onChange={e => setF({ ...f, title: e.target.value })} /></label>
        <label>Описание<textarea value={f.description} onChange={e => setF({ ...f, description: e.target.value })} /></label>
        <label style={{ display: 'flex', gap: 8, alignItems: 'center', textTransform: 'none', fontFamily: 'var(--sans)', fontSize: 14 }}>
          <input type="checkbox" checked={f.is_public} onChange={e => setF({ ...f, is_public: e.target.checked })} style={{ height: 18, width: 18 }} />
          Публичная — видна по ссылке без входа</label>
        <button className="btn" type="submit">Сохранить</button>
      </form>
    </Modal>
  )
}
