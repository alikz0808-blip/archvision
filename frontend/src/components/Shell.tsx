import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth'
import { Icon } from './ui'

export default function Shell() {
  const { user, signOut } = useAuth()
  const nav = useNavigate()
  const initials = (user?.name || '?').split(/\s+/).map(s => s[0]).slice(0, 2).join('').toUpperCase()
  const item = ({ isActive }: { isActive: boolean }) => `rail-btn ${isActive ? 'is-active' : ''}`
  return (
    <div className="shell">
      <aside className="rail">
        <NavLink end className={item} to="/app">{Icon.hub}<span className="lbl">Мои объекты</span></NavLink>
        <NavLink className={item} to="/app/new">{Icon.plus}<span className="lbl">Новый анализ</span></NavLink>
        <NavLink className={item} to="/app/favorites">{Icon.star}<span className="lbl">Избранное</span></NavLink>
        <NavLink className={item} to="/app/collections">{Icon.star}<span className="lbl">Коллекции</span></NavLink>
        <NavLink className={item} to="/app/suggestions">{Icon.arrow}<span className="lbl">Мои правки</span></NavLink>
        <span className="rail-sep" />
        <NavLink className={item} to="/examples">{Icon.arrow}<span className="lbl">Каталог</span></NavLink>
        <NavLink className={item} to="/compare">{Icon.arrow}<span className="lbl">Сравнение</span></NavLink>
        <NavLink className={item} to="/ai">{Icon.arrow}<span className="lbl">ИИ-модель</span></NavLink>
        <button className="rail-btn" onClick={() => { signOut(); nav('/') }}>{Icon.logout}<span className="lbl">Выйти</span></button>
      </aside>
      <main className="main">
        <div className="topbar">
          <div className="crumbs">ArchVision AI · <b>кабинет</b></div>
          <div className="top-actions">
            <span className="chip">{user?.role_label}</span>
            <div className="avatar" title={user?.email}>{initials}</div>
          </div>
        </div>
        <Outlet />
      </main>
    </div>
  )
}
