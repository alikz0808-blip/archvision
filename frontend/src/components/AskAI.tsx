import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api } from '../api'

type Msg = { role: 'user' | 'assistant'; text: string; mode?: string }

/** Чат «Спросить ИИ» о конкретном здании. Ответы опираются на разбор объекта. */
export default function AskAI({ slug, name, onClose }: { slug: string; name: string; onClose: () => void }) {
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const [info, setInfo] = useState<{ mode: string; suggestions: string[] } | null>(null)
  const list = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)

  useEffect(() => { api.askInfo(slug).then(setInfo).catch(() => {}); input.current?.focus() }, [slug])
  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight, behavior: 'smooth' }) }, [msgs, busy])
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [onClose])

  async function send(text: string) {
    const question = text.trim()
    if (!question || busy) return
    const history = msgs.map(m => ({ role: m.role, text: m.text }))
    setMsgs(m => [...m, { role: 'user', text: question }]); setQ(''); setBusy(true)
    try {
      const r = await api.ask(slug, question, history)
      setMsgs(m => [...m, { role: 'assistant', text: r.answer, mode: r.mode }])
    } catch (e) {
      setMsgs(m => [...m, { role: 'assistant', text: `Не удалось получить ответ: ${(e as Error).message}` }])
    } finally { setBusy(false) }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); send(q) }

  return (
    <aside className="ask-panel" role="dialog" aria-label={`Вопросы ИИ о здании ${name}`}>
      <header>
        <div><span className="eyebrow">Спросить ИИ</span><b>{name}</b></div>
        <button className="ask-x" onClick={onClose} aria-label="Закрыть">×</button>
      </header>
      <div className="ask-list" ref={list}>
        {!msgs.length && <div className="ask-empty">
          <p className="sub">Задайте любой вопрос об этом здании: история, архитектор, конструкция, материалы, сейсмический риск, похожие здания.</p>
          <div className="ask-sugg">{(info?.suggestions ?? []).map(s => <button key={s} onClick={() => send(s)}>{s}</button>)}</div>
        </div>}
        {msgs.map((m, i) => <div key={i} className={`ask-msg ${m.role}`}>
          <p>{m.text}</p>
          {m.mode && <span className="mono">{m.mode === 'claude' ? 'Claude · по данным разбора' : m.mode === 'off_topic' ? 'ArchVision' : 'ArchVision · ответ из данных разбора'}</span>}
        </div>)}
        {busy && <div className="ask-msg assistant"><p className="ask-dots"><i /><i /><i /></p></div>}
      </div>
      <form className="ask-form" onSubmit={submit}>
        <textarea ref={input} rows={2} value={q} maxLength={600} placeholder="Например: почему у здания такой класс уязвимости?"
          onChange={e => setQ(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(q) } }} />
        <button className="btn" disabled={busy || q.trim().length < 2}>Спросить</button>
      </form>
      <div className="ask-foot mono">{info?.mode === 'claude' ? 'Отвечает Claude по карточке здания' : 'Локальный режим: ответы из данных каталога'} · не заменяет экспертизу</div>
    </aside>
  )
}
