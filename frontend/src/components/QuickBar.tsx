import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'

const LINKS: [string, string][] = [
  ['/', 'Главная'], ['/assess', 'Оценить здание'], ['/atlas', 'Атлас Алматы'], ['/examples', 'Каталог и поиск здания'], ['/map', 'Карта объектов'],
  ['/timeline', 'Хронология'], ['/compare', 'Сравнение'], ['/stats', 'Статистика'], ['/ai', 'ИИ-модель'],
]

/** Плавающая панель на всех страницах: меню разделов и кнопка «наверх». */
export default function QuickBar() {
  const [open, setOpen] = useState(false)
  const [scrolled, setScrolled] = useState(false)
  const loc = useLocation()
  useEffect(() => setOpen(false), [loc.pathname])
  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 400)
    window.addEventListener('scroll', on, { passive: true })
    return () => window.removeEventListener('scroll', on)
  }, [])
  return (
    <div className="quick-bar">
      {open && <nav className="quick-menu" aria-label="Разделы сайта">
        {LINKS.map(([to, l]) => <Link key={to} to={to} className={loc.pathname === to ? 'on' : ''}>{l}</Link>)}
        <span className="quick-note">✦ «Спросить ИИ» — на странице любого здания</span>
      </nav>}
      {scrolled && <button className="to-top" title="Наверх" onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}>↑</button>}
      <button className="quick-btn" aria-expanded={open} onClick={() => setOpen(o => !o)}>{open ? '× Закрыть' : '☰ Разделы'}</button>
    </div>
  )
}
