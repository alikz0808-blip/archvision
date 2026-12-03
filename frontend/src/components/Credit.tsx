import type { Photo } from '../api'

/** Подпись к фото по требованиям лицензии: автор, лицензия, ссылка на источник. */
export default function Credit({ p, light = false }: { p: Photo; light?: boolean }) {
  const style = light ? { color: 'rgba(255,255,255,.8)' } : undefined
  return (
    <span className="credit" style={style}>
      Фото: {p.author || 'автор не указан'} · {p.license_url ? <a href={p.license_url} target="_blank" rel="noreferrer" style={style}>{p.license}</a> : p.license}
      {' · '}<a href={p.page ?? undefined} target="_blank" rel="noreferrer" style={style}>Wikimedia Commons</a>
    </span>
  )
}
