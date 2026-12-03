import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { Icon } from '../components/ui'

export default function NewObject() {
  const nav = useNavigate()
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const [title, setTitle] = useState('')
  const [mode, setMode] = useState<'deep' | 'express'>('deep')
  const [coords, setCoords] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [over, setOver] = useState(false)

  const pick = (f: File | undefined) => {
    if (!f) return
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(f.type)) { setError('Нужно фото JPEG, PNG или WebP'); return }
    setError(''); setFile(f); setPreview(URL.createObjectURL(f))
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!file) { setError('Выберите фото'); return }
    const fd = new FormData()
    fd.append('photo', file)
    fd.append('title', title)
    fd.append('mode', mode)
    if (coords.trim()) {
      const m = coords.replace(/\s/g, '').match(/^(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)$/)
      if (!m) { setError('Координаты в формате «43.2381, 76.8892»'); return }
      fd.append('lat', m[1]); fd.append('lon', m[2])
    }
    setBusy(true); setError('')
    try {
      const b = await api.createBuilding(fd)
      nav(`/app/objects/${b.id}`)
    } catch (err) { setError((err as Error).message); setBusy(false) }
  }

  return (
    <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="view-title fade-in"><div><span className="eyebrow">Новый объект</span><h1>Загрузите <span className="script">фото</span></h1></div></div>
      <div className="grid g-2 fade-in">
        <label className={`drop ${over ? 'over' : ''}`} style={{ display: 'block', padding: preview ? 0 : 40, overflow: 'hidden', minHeight: 320 }}
          onDragOver={e => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
          onDrop={e => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files[0]) }}>
          <input type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={e => pick(e.target.files?.[0])} />
          {preview ? <img src={preview} alt="" style={{ width: '100%', height: '100%', objectFit: 'cover', minHeight: 320 }} /> : <>
            <span className="round-ic" style={{ margin: '40px auto 0', background: 'var(--ink)', color: 'var(--cream)' }}>{Icon.up}</span>
            <h3>Перетащите фото здания</h3>
            <p className="sub">или нажмите, чтобы выбрать. JPEG/PNG/WebP до 20 МБ.<br />Координаты возьмутся из EXIF GPS, если они есть в снимке.</p>
          </>}
        </label>
        <div className="glass card form">
          <label>Название<input value={title} onChange={e => setTitle(e.target.value)} placeholder="Например: Жилой дом на ул. Абая" /></label>
          <label>Координаты (если в фото нет GPS)
            <input value={coords} onChange={e => setCoords(e.target.value)} placeholder="43.2381, 76.8892" inputMode="decimal" />
          </label>
          <div>
            <div className="lbl-text">Режим анализа</div>
            <div className="mode-pick">
              <button type="button" className={mode === 'express' ? 'is-active' : ''} onClick={() => setMode('express')}>
                <b>Экспресс-осмотр</b><span>M0, M1, M2, M5 — быстрее, без Wikidata</span></button>
              <button type="button" className={mode === 'deep' ? 'is-active' : ''} onClick={() => setMode('deep')}>
                <b>Глубокий разбор</b><span>Все модули MVP, включая Wikidata</span></button>
            </div>
          </div>
          {error && <div className="form-error">{error}</div>}
          <button className="btn" type="submit" disabled={busy} style={{ justifyContent: 'space-between' }}>
            {busy ? 'Загрузка…' : 'Запустить анализ'} <span className="btn-ic">{Icon.arrow}</span></button>
          <p className="sub" style={{ margin: 0 }}>Конструктивная и сейсмическая оценка — предварительный скрининг, не заключение экспертизы.</p>
        </div>
      </div>
    </form>
  )
}
