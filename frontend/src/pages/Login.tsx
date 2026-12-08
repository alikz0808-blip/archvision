import { thumb } from '../thumb'
import { useEffect, useState, type FormEvent } from 'react'
import { Navigate, useSearchParams } from 'react-router-dom'
import { api, type Role, type ShowcaseItem } from '../api'
import { useAuth } from '../auth'
import Credit from '../components/Credit'

export default function Login() {
  const { user, signIn } = useAuth()
  const [params] = useSearchParams()
  const [mode, setMode] = useState<'login' | 'register'>(params.get('register') ? 'register' : 'login')
  const [form, setForm] = useState({ email: '', name: '', password: '', role: 'student' as Role })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [photo, setPhoto] = useState<ShowcaseItem | null>(null)
  useEffect(() => { api.showcase().then(xs => setPhoto(xs.find(x => x.slug === 'hagia-sophia' && x.photo) ?? xs.find(x => x.photo) ?? null)).catch(() => {}) }, [])
  if (user) return <Navigate to="/app" replace />

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    // свои проверки вместо всплывающих подсказок браузера: на телефоне их почти не видно (КТ4)
    const email = form.email.trim()
    if (mode === 'register' && !form.name.trim()) { setError('Введите имя'); return }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) { setError('Проверьте email: нужен адрес вида name@mail.ru'); return }
    if (form.password.length < 8) { setError(`Пароль слишком короткий: нужно не меньше 8 символов (сейчас ${form.password.length})`); return }
    setError(''); setBusy(true)
    try {
      const r = mode === 'login' ? await api.login({ email, password: form.password }) : await api.register({ ...form, email })
      signIn(r.token, r.user)
    } catch (err) { setError((err as Error).message) } finally { setBusy(false) }
  }
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value })

  return (
    <div className="auth-page">
      <figure className="auth-photo hero-photo">
        {photo?.photo && <><img src={thumb(photo.photo.url, 1280)} alt={photo.name_ru} />
          <figcaption className="cap"><div><b>{photo.name_ru}</b></div><Credit p={photo.photo} light /></figcaption></>}
      </figure>
      <form className="auth-card" onSubmit={submit} noValidate>
        <span className="eyebrow">ArchVision AI · кабинет</span>
        <h1>{mode === 'login' ? 'Вход' : 'Регистрация'}</h1>
        <div className="role-switch" style={{ marginBottom: 24 }}>
          <button type="button" className={mode === 'login' ? 'is-active' : ''} onClick={() => setMode('login')}>Вход</button>
          <button type="button" className={mode === 'register' ? 'is-active' : ''} onClick={() => setMode('register')}>Регистрация</button>
        </div>
        <div className="form">
          {mode === 'register' && <label>Имя<input required value={form.name} onChange={set('name')} autoComplete="name" /></label>}
          <label>Email<input required type="email" inputMode="email" autoCapitalize="none" autoCorrect="off" spellCheck={false} value={form.email} onChange={set('email')} autoComplete="email" /></label>
          <label>Пароль<input required type="password" minLength={8} value={form.password} onChange={set('password')}
            autoComplete={mode === 'login' ? 'current-password' : 'new-password'} />
            {mode === 'register' && <span className="field-hint">Не меньше 8 символов</span>}</label>
          {mode === 'register' && (
            <label>Роль
              <select value={form.role} onChange={set('role')}>
                <option value="student">Студент — разбор и сравнение</option>
                <option value="architect">Архитектор — плюс ручные утверждения</option>
              </select>
            </label>)}
          {error && <div className="form-error">{error}</div>}
          <button className="btn" disabled={busy} type="submit" style={{ justifyContent: 'space-between' }}>
            {busy ? (mode === 'login' ? 'Вхожу…' : 'Создаю аккаунт…') : mode === 'login' ? 'Войти' : 'Создать аккаунт'} <span>→</span></button>
          {busy && <span className="field-hint">Если сайт долго не открывали, сервер просыпается до минуты.</span>}
        </div>
      </form>
    </div>
  )
}
