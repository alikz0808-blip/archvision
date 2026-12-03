import { Link, NavLink } from 'react-router-dom'
import { useAuth } from '../auth'

export default function SiteHeader() {
  const { user } = useAuth()
  return (
    <header className="site-head">
      <div className="wrap">
        <Link className="brand" to="/"><b>ArchVision AI</b><span>GASA Vision</span></Link>
        <nav className="site-nav">
          <NavLink to="/examples" className={({ isActive }) => (isActive ? 'active' : '')}>Каталог объектов</NavLink>
          <a href="/#method">Как это работает</a>
          <a href="/#team">Команда</a>
        </nav>
        <div className="site-actions">
          {user
            ? <Link className="btn ghost" to="/app" style={{ height: 36 }}>Мой анализ</Link>
            : <><Link to="/login">Войти</Link><Link className="btn" to="/login?register=1" style={{ height: 36 }}>Проанализировать здание</Link></>}
        </div>
      </div>
    </header>
  )
}
