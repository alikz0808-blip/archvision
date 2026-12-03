import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'

export const GROUP_COLOR: Record<string, string> = { masonry: '#8a6a4f', concrete: '#6e6c68', steel: '#2f5d7c', timber: '#5f7a3f' }
export const GROUP_LABEL: Record<string, string> = { masonry: 'Кладка', concrete: 'Бетон', steel: 'Сталь', timber: 'Дерево' }

/** Горизонтальная столбчатая диаграмма (SVG без библиотек). */
export function HBars({ data, color = 'var(--ink)', unit = '', max }: { data: [string, number][]; color?: string | ((label: string) => string); unit?: string; max?: number }) {
  const m = max ?? Math.max(1, ...data.map(d => d[1]))
  return (
    <div className="hbars">
      {data.map(([label, v]) => (
        <div key={label} className="hbar">
          <span className="hbar-l" title={label}>{label}</span>
          <span className="hbar-track"><i style={{ width: `${(v / m) * 100}%`, background: typeof color === 'function' ? color(label) : color }} /></span>
          <span className="hbar-v">{Number.isInteger(v) ? v : v.toFixed(2)}{unit}</span>
        </div>))}
    </div>
  )
}

/** Вертикальные столбцы — для распределений (эпохи, классы). */
export function VBars({ data, height = 160 }: { data: [string, number][]; height?: number }) {
  const m = Math.max(1, ...data.map(d => d[1]))
  return (
    <div className="vbars" style={{ height }}>
      {data.map(([label, v]) => (
        <div key={label} className="vbar" title={`${label}: ${v}`}>
          <span className="vbar-v">{v}</span>
          <i style={{ height: `${(v / m) * (height - 44)}px` }} />
          <span className="vbar-l">{label}</span>
        </div>))}
    </div>
  )
}

export function Modal({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [onClose])
  if (!open) return null
  return (
    <div className="modal-bg" onMouseDown={e => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head"><h3>{title}</h3><button className="pill" onClick={onClose} aria-label="Закрыть">✕</button></div>
        {children}
      </div>
    </div>
  )
}

// ---------- уведомления ----------
const ToastCtx = createContext<(m: string) => void>(() => {})
export function ToastProvider({ children }: { children: ReactNode }) {
  const [msg, setMsg] = useState('')
  const timer = useRef(0)
  const show = useCallback((m: string) => { setMsg(m); window.clearTimeout(timer.current); timer.current = window.setTimeout(() => setMsg(''), 3000) }, [])
  return <ToastCtx.Provider value={show}>{children}<div className={`toast ${msg ? 'show' : ''}`} role="status">{msg}</div></ToastCtx.Provider>
}
export const useToast = () => useContext(ToastCtx)

// ---------- корзина сравнения ----------
const KEY = 'archvision-compare'
interface CompareState { slugs: string[]; toggle: (s: string) => void; has: (s: string) => boolean; clear: () => void }
const CompareCtx = createContext<CompareState | null>(null)
export function CompareProvider({ children }: { children: ReactNode }) {
  const [slugs, setSlugs] = useState<string[]>(() => { try { return JSON.parse(localStorage.getItem(KEY) || '[]') } catch { return [] } })
  useEffect(() => { localStorage.setItem(KEY, JSON.stringify(slugs)) }, [slugs])
  const toggle = (s: string) => setSlugs(xs => xs.includes(s) ? xs.filter(x => x !== s) : [...xs, s].slice(-4))
  return (
    <CompareCtx.Provider value={{ slugs, toggle, has: s => slugs.includes(s), clear: () => setSlugs([]) }}>
      {children}
      {slugs.length > 0 && (
        <div className="compare-tray">
          <span className="mono">Сравнение · {slugs.length}/4</span>
          <Link className="btn" to={`/compare?slugs=${slugs.join(',')}`} style={{ height: 36 }}>Сравнить →</Link>
          <button className="pill" onClick={() => setSlugs([])}>Очистить</button>
        </div>)}
    </CompareCtx.Provider>
  )
}
export const useCompare = () => {
  const v = useContext(CompareCtx)
  if (!v) throw new Error('CompareProvider')
  return v
}

export function CompareButton({ slug, small = false }: { slug: string; small?: boolean }) {
  const c = useCompare()
  const on = c.has(slug)
  return (
    <button className={small ? 'pill' : 'btn ghost'} aria-pressed={on} style={small ? undefined : { height: 40 }}
      onClick={e => { e.preventDefault(); e.stopPropagation(); c.toggle(slug) }}>
      {on ? '✓ В сравнении' : '+ Сравнить'}
    </button>
  )
}

export function Loading({ text = 'Загрузка…' }: { text?: string }) {
  return <div className="wrap" style={{ padding: '48px 32px' }}><span className="mono">{text}</span></div>
}
