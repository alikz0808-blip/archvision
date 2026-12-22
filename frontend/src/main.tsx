import { StrictMode, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth'
import { CompareProvider, ToastProvider } from './components/kit'
import Shell from './components/Shell'
import WakeNotice from './components/WakeNotice'
import QuickBar from './components/QuickBar'
import SiteHeader from './components/SiteHeader'
import { AdminAudit, AdminEdit, AdminImport, AdminLayout, AdminModeration, AdminObjects, AdminOverview, AdminUsers, AdminZones } from './pages/Admin'
import AiPage from './pages/AiPage'
import AssessPage from './pages/AssessPage'
import AtlasPage from './pages/AtlasPage'
import Catalog from './pages/Catalog'
import MyCollections, { CollectionView, MySuggestions } from './pages/Collections'
import Compare from './pages/Compare'
import Example from './pages/Example'
import Hub from './pages/Hub'
import Landing from './pages/Landing'
import Login from './pages/Login'
import MapPage from './pages/MapPage'
import NewObject from './pages/NewObject'
import Stats from './pages/Stats'
import Studio from './pages/Studio'
import Timeline from './pages/Timeline'
import './styles/theme.css'

// iOS Safari включает :active (анимацию нажатия) только если на странице есть обработчик касаний
document.addEventListener('touchstart', () => {}, { passive: true })

function Private({ children }: { children: ReactNode }) {
  const { user, ready } = useAuth()
  if (!ready) return null
  return user ? <>{children}</> : <Navigate to="/login" replace />
}

function Site() {
  return <><SiteHeader /><WakeNotice /><Outlet /><QuickBar /></>
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <AuthProvider>
      <BrowserRouter>
        <ToastProvider>
          <CompareProvider>
            <Routes>
              <Route element={<Site />}>
                <Route path="/" element={<Landing />} />
                <Route path="/examples" element={<Catalog />} />
                <Route path="/examples/:slug" element={<Example />} />
                <Route path="/map" element={<MapPage />} />
                <Route path="/assess" element={<AssessPage />} />
                <Route path="/atlas" element={<AtlasPage />} />
                <Route path="/timeline" element={<Timeline />} />
                <Route path="/compare" element={<Compare />} />
                <Route path="/stats" element={<Stats />} />
                <Route path="/ai" element={<AiPage />} />
                <Route path="/collections/:id" element={<CollectionView />} />
                <Route path="/login" element={<Login />} />
                <Route path="/admin" element={<AdminLayout />}>
                  <Route index element={<AdminOverview />} />
                  <Route path="objects" element={<AdminObjects />} />
                  <Route path="objects/:id" element={<AdminEdit />} />
                  <Route path="import" element={<AdminImport />} />
                  <Route path="moderation" element={<AdminModeration />} />
                  <Route path="audit" element={<AdminAudit />} />
                  <Route path="zones" element={<AdminZones />} />
                  <Route path="users" element={<AdminUsers />} />
                </Route>
                <Route path="/app" element={<Private><Shell /></Private>}>
                  <Route index element={<Hub />} />
                  <Route path="favorites" element={<Hub onlyFavorites />} />
                  <Route path="new" element={<NewObject />} />
                  <Route path="objects/:id" element={<Studio />} />
                  <Route path="collections" element={<MyCollections />} />
                  <Route path="suggestions" element={<MySuggestions />} />
                </Route>
              </Route>
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </CompareProvider>
        </ToastProvider>
      </BrowserRouter>
    </AuthProvider>
  </StrictMode>,
)
