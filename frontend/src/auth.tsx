import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, token, type Meta, type User } from './api'

interface AuthState {
  user: User | null
  meta: Meta | null
  ready: boolean
  signIn: (t: string, u: User) => void
  signOut: () => void
}

const Ctx = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [meta, setMeta] = useState<Meta | null>(null)
  const [ready, setReady] = useState(false)

  useEffect(() => {
    api.meta().then(setMeta).catch(() => {})
    if (!token.get()) { setReady(true); return }
    api.me().then(setUser).catch(() => token.set(null)).finally(() => setReady(true))
  }, [])

  useEffect(() => {
    const onLogout = () => setUser(null)
    window.addEventListener('archvision-logout', onLogout)
    return () => window.removeEventListener('archvision-logout', onLogout)
  }, [])

  const value: AuthState = {
    user, meta, ready,
    signIn: (t, u) => { token.set(t); setUser(u) },
    signOut: () => { token.set(null); setUser(null) },
  }
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useAuth() {
  const v = useContext(Ctx)
  if (!v) throw new Error('useAuth вне AuthProvider')
  return v
}
