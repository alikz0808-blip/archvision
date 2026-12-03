import { StrictMode, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth'
import Shell from './components/Shell'
import SiteHeader from './components/SiteHeader'
import Example, { Examples } from './pages/Example'
import Hub from './pages/Hub'
import Landing from './pages/Landing'
import Login from './pages/Login'
import NewObject from './pages/NewObject'
import Studio from './pages/Studio'
import './styles/theme.css'

function Private({ children }: { children: ReactNode }) {
  const { user, ready } = useAuth()
  if (!ready) return null
  return user ? <>{children}</> : <Navigate to="/login" replace />
}

function Site() {
  return <><SiteHeader /><Outlet /></>
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Site />}>
            <Route path="/" element={<Landing />} />
            <Route path="/examples" element={<Examples />} />
            <Route path="/examples/:slug" element={<Example />} />
            <Route path="/login" element={<Login />} />
            <Route path="/app" element={<Private><Shell /></Private>}>
              <Route index element={<Hub />} />
              <Route path="favorites" element={<Hub onlyFavorites />} />
              <Route path="new" element={<NewObject />} />
              <Route path="objects/:id" element={<Studio />} />
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  </StrictMode>,
)
