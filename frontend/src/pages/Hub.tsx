import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Building } from '../api'
import { useAuth } from '../auth'
import { AuthedImage, Empty, Icon, Tier, fmtDate } from '../components/ui'

export default function Hub({ onlyFavorites = false }: { onlyFavorites?: boolean }) {
  const { user } = useAuth()
  const [items, setItems] = useState<Building[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let alive = true
    const load = () => api.buildings().then(b => alive && setItems(b)).catch(e => alive && setError(e.message))
    load()
    const t = setInterval(load, 4000) // пока идут прогоны, список обновляется
    return () => { alive = false; clearInterval(t) }
  }, [])

  const list = (items || []).filter(b => !onlyFavorites || b.favorite)
  const done = list.filter(b => b.latest_run?.status === 'done')
  const avg = done.length ? done.reduce((s, b) => s + (b.latest_run?.overall_confidence || 0), 0) / done.length : null

  return (
    <>
      <div className="view-title fade-in">
        <div><span className="eyebrow">Hub · {user?.role_label}</span>
          <h1>{onlyFavorites ? <>Избранные <span className="script">объекты</span></> : <>Мои <span className="script">объекты</span></>}</h1></div>
        <Link className="btn" to="/app/new">Новый объект <span className="btn-ic">{Icon.plus}</span></Link>
      </div>
      {error && <div className="form-error">{error}</div>}
      {items && list.length === 0 && (
        <Empty title={onlyFavorites ? 'В избранном пока пусто' : 'Объектов пока нет'}>
          {onlyFavorites ? 'Отметьте объект звёздочкой в студии.' : <>Загрузите фото здания — система разберёт его на факты и гипотезы. <br /><br /><Link className="btn" to="/app/new">Загрузить фото <span className="btn-ic">{Icon.arrow}</span></Link></>}
        </Empty>
      )}
      {list.length > 0 && (
        <div className="grid g-main fade-in">
          <div className="glass card">
            <h3>Объекты</h3>
            {list.map(b => (
              <Link className="obj" key={b.id} to={`/app/objects/${b.id}`}>
                <div className="thumb"><AuthedImage mediaId={b.photo_id} alt={b.title} /></div>
                <div><b>{b.title}{b.favorite ? ' ★' : ''}</b>
                  <span>v{b.latest_run?.version ?? '—'} · {fmtDate(b.created_at)} · {b.latest_run?.status === 'done'
                    ? `достоверность ${(b.latest_run.overall_confidence ?? 0).toFixed(2)}`
                    : b.latest_run?.status === 'failed' ? 'ошибка прогона' : 'анализ выполняется…'}</span></div>
                <Tier tier={b.latest_run?.risk_tier ?? null} />
              </Link>
            ))}
          </div>
          <div className="dark-card">
            <span className="eyebrow" style={{ color: 'rgba(244,238,230,.55)' }}>Средняя достоверность</span>
            <h3 style={{ fontFamily: 'var(--display)', fontSize: 46, margin: '14px 0 4px' }}>{avg == null ? '—' : avg.toFixed(2)}</h3>
            <p className="sub">По {done.length} завершённым прогонам. Достоверность растёт, когда к фото добавляются независимые источники: OSM, Wikidata, ваши утверждения.</p>
          </div>
        </div>
      )}
    </>
  )
}
