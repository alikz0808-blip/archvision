import { Link, NavLink } from 'react-router-dom'
import { can } from '../api'
import { useAuth } from '../auth'

const NAV: [string, string][] = [['/assess', 'Оценить здание'], ['/atlas', 'Атлас Алматы'], ['/examples', 'Каталог'], ['/map', 'Карта'], ['/timeline', 'Хронология'], ['/ai', 'ИИ-модель']]

export default function SiteHeader() {
  const { user } = useAuth()
  return (
    <header className="site-head">
      <div className="wrap">
        <Link className="brand" to="/"><b>ArchVision AI</b><span>GASA Vision</span></Link>
        <nav className="site-nav">
          {NAV.map(([to, l]) => <NavLink key={to} to={to} className={({ isActive }) => (isActive ? 'active' : '')}>{l}</NavLink>)}
        </nav>
        <div className="site-actions">
          {can(user, 'catalog_edit') && <NavLink to="/admin">Админка</NavLink>}
          {user
            ? <Link className="btn ghost" to="/app" style={{ height: 36 }}>Кабинет</Link>
            : <><Link to="/login">Войти</Link><Link className="btn" to="/login?register=1" style={{ height: 36 }}>Регистрация</Link></>}
        </div>
      </div>
    </header>
  )
}
