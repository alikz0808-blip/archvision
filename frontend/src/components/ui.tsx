import { useEffect, useState, type ReactNode } from 'react'
import { api, type ClaimStatus } from '../api'

const STATUS_CLASS: Record<ClaimStatus, string> = { fact: 'fact', hypothesis: 'hyp', conflict: 'conflict', verified: 'verified', rejected: 'src' }
export const STATUS_LABEL: Record<ClaimStatus, string> = { fact: 'факт', hypothesis: 'гипотеза', conflict: 'конфликт', verified: 'проверено', rejected: 'отклонено' }

export function StatusChip({ status }: { status: ClaimStatus }) {
  return <span className={`chip ${STATUS_CLASS[status]}`}>{STATUS_LABEL[status]}</span>
}

export function ConfBar({ value }: { value: number }) {
  return (
    <div className="conf">
      <div className="conf-bar"><i style={{ width: `${Math.round(value * 100)}%` }} /></div>
      {value.toFixed(2)}
    </div>
  )
}

export function Ring({ value, size = 64 }: { value: number | null; size?: number }) {
  const v = value ?? 0
  return (
    <div className="ring" style={{ ['--v' as string]: Math.round(v * 100), width: size, height: size }}>
      <span style={{ width: size - 14, height: size - 14, fontSize: size < 56 ? 11 : 14 }}>{value == null ? '—' : v.toFixed(2)}</span>
    </div>
  )
}

export const TIER_COLOR: Record<string, string> = {
  low: '#7f9a76', moderate: '#c2a35a', elevated: '#c47a45', high: '#a6452f', insufficient_data: '#9b9187',
}
export const TIER_LABEL: Record<string, string> = {
  low: 'Низкий', moderate: 'Умеренный', elevated: 'Повышенный', high: 'Высокий', insufficient_data: 'Недостаточно данных',
}

export function Tier({ tier }: { tier: string | null }) {
  if (!tier) return <span className="tier" style={{ color: 'var(--muted)' }}>—</span>
  return <span className="tier"><i style={{ background: TIER_COLOR[tier] }} />{TIER_LABEL[tier]}</span>
}

/** Фото доступно только с токеном, поэтому грузим его как blob. */
export function AuthedImage({ mediaId, alt, className }: { mediaId: number | null; alt: string; className?: string }) {
  const [url, setUrl] = useState<string | null>(null)
  useEffect(() => {
    if (!mediaId) return
    let obj: string | null = null
    let alive = true
    api.media(mediaId).then(b => { if (alive) { obj = URL.createObjectURL(b); setUrl(obj) } }).catch(() => {})
    return () => { alive = false; if (obj) URL.revokeObjectURL(obj) }
  }, [mediaId])
  if (!url) return <div className={className} style={{ background: '#3a332c' }} />
  return <img src={url} alt={alt} className={className} style={{ objectFit: 'cover', width: '100%', height: '100%' }} />
}

export const Icon = {
  hub: <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6"><path d="M3 9l7-6 7 6v8H3z" /><path d="M8 17v-5h4v5" /></svg>,
  plus: <svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.6"><path d="M9 3v12M3 9h12" /></svg>,
  star: <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6"><path d="M10 2.5l2.3 4.8 5.2.7-3.8 3.6.9 5.2L10 14.3l-4.6 2.5.9-5.2L2.5 8l5.2-.7z" /></svg>,
  arrow: <svg width="14" height="14" viewBox="0 0 14 14" fill="none"><path d="M1 7h12M8 2l5 5-5 5" stroke="currentColor" strokeWidth="1.6" /></svg>,
  up: <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6"><path d="M8 13V3M3 8l5-5 5 5" /></svg>,
  logout: <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6"><path d="M8 3H4v14h4M12 6l4 4-4 4M16 10H7" /></svg>,
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="glass card" style={{ textAlign: 'center', padding: 48 }}><h3>{title}</h3><div className="sub">{children}</div></div>
}

export function fmtDate(s: string | null) {
  return s ? new Date(s).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—'
}
