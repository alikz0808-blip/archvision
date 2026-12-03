// Тонкий клиент к FastAPI. Токен хранится в localStorage.
export type Role = 'student' | 'architect'
export interface User { id: number; email: string; name: string; role: Role; role_label: string }
export type ClaimStatus = 'fact' | 'hypothesis' | 'conflict' | 'verified' | 'rejected'
export interface EvidenceItem {
  id: number; source_kind: string; module: string; value: unknown; value_label: string
  module_confidence: number; weight: number; excerpt: string; snapshot_id: number | null
}
export interface Claim {
  id: number; attribute: string; label: string; value: unknown; value_label: string
  alternatives: { value: unknown; value_label: string; confidence?: number }[]
  confidence: number; status: ClaimStatus; status_label: string; explanation: string; evidence: EvidenceItem[]
}
export interface RunBrief {
  id: number; version: number; mode: 'express' | 'deep'; trigger: string
  status: 'queued' | 'running' | 'done' | 'failed'; overall_confidence: number | null
  started_at: string | null; finished_at: string | null; risk_tier: string | null; error: string | null
}
export interface Risk {
  tier: string; tier_label: string; vulnerability_class: string | null; confidence: number; status: string
  hazard: { status?: string; intensity?: number; place?: string; source?: string; distance_km?: number; score?: number; note?: string }
  missing: string[]; factors: { code: string; severity: number; attribute: string | null; note: string }[]
}
export interface RunFull extends RunBrief {
  building_id: number; pipeline_version: string; weakest_attribute: string | null
  modules: { module: string; status: string; note: string | null; duration_ms: number; data: Record<string, unknown> }[]
  claims: Claim[]; risk: Risk | null
}
export interface Building {
  id: number; title: string; lat: number | null; lon: number | null; location_source: string | null
  created_at: string; favorite: boolean; photo_id: number | null; latest_run: RunBrief | null; runs: RunBrief[]
  assertions?: { id: number; attribute: string; label: string; value: unknown; value_label: string; comment: string; created_at: string }[]
}
export interface Meta {
  attributes: Record<string, { label: string; kind: 'category' | 'number' | 'text'; options: Record<string, string> | null }>
  sources: Record<string, { title: string; reliability: number }>
}
export interface Diff {
  from: number; to: number; from_confidence: number | null; to_confidence: number | null
  changes: { attribute: string; label: string; from: DiffSide | null; to: DiffSide | null; new_sources: string[] }[]
}
interface DiffSide { value_label: string; confidence: number; status: ClaimStatus }

// ---------- Каталог примеров ----------
export interface Photo { file: string; url: string; page: string; w: number; h: number; author: string; license: string; license_url?: string }
export interface ShowcaseItem {
  slug: string; name_ru: string; name_en: string; city: string; country: string; architects: string[]; year: number | null
  overall_confidence: number; photo: Photo; risk_tier: string; vulnerability_class: string | null
}
export interface ShowcaseEvidence {
  source_kind: string; source_title: string; reliability: number; module: string; value: unknown; value_label: string
  module_confidence: number; weight: number; excerpt: string
}
export interface ShowcaseClaim extends Omit<Claim, 'id' | 'evidence'> { evidence: ShowcaseEvidence[] }
export interface Footprint { id: string; name: string | null; area_m2: number; length_m: number; width_m: number; vertices: number; shape: string; contains_point: boolean }
export interface ShowcaseDetail {
  slug: string; qid: string; name_ru: string; name_full_ru: string; name_en: string; city: string; country: string
  coords: { lat: number; lon: number }; wiki_ru: string; extract_ru: string; photos: Photo[]; plan: Photo | null; notes: string[]
  architects: string[]; year: number | null; overall_confidence: number; weakest_attribute: string | null
  claims: ShowcaseClaim[]; footprint: Footprint | null; risk: Risk
  sources: { wikidata: string; osm_license: string; osm_retrieved: string | null }
}
export interface SiteFeature { id: string; k: string; name: string | null; levels: string | null; geom: [number, number][] }
export interface SitePlan { bbox: number[]; center: [number, number]; features: SiteFeature[]; retrieved: string; license: string }

const TOKEN_KEY = 'archvision-token'
export const token = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string | null) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY)),
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const t = token.get()
  if (t) headers.set('Authorization', `Bearer ${t}`)
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  const res = await fetch(`/api${path}`, { ...init, headers })
  if (res.status === 401 && t) { token.set(null); window.dispatchEvent(new Event('archvision-logout')) }
  if (!res.ok) {
    let msg = `Ошибка ${res.status}`
    try {
      const body = await res.json()
      msg = typeof body.detail === 'string' ? body.detail : Array.isArray(body.detail) ? body.detail.map((d: { msg: string }) => d.msg.replace(/^Value error, /, '')).join('; ') : msg
    } catch { /* ответ не JSON */ }
    throw new ApiError(res.status, msg)
  }
  if (res.status === 204) return undefined as T
  const type = res.headers.get('content-type') || ''
  return (type.includes('json') ? res.json() : res.blob()) as Promise<T>
}

export const api = {
  register: (b: { email: string; name: string; password: string; role: Role }) =>
    request<{ token: string; user: User }>('/auth/register', { method: 'POST', body: JSON.stringify(b) }),
  login: (b: { email: string; password: string }) =>
    request<{ token: string; user: User }>('/auth/login', { method: 'POST', body: JSON.stringify(b) }),
  me: () => request<User>('/me'),
  meta: () => request<Meta>('/meta'),
  buildings: () => request<Building[]>('/buildings'),
  building: (id: number) => request<Building>(`/buildings/${id}`),
  createBuilding: (form: FormData) => request<Building>('/buildings', { method: 'POST', body: form }),
  deleteBuilding: (id: number) => request<void>(`/buildings/${id}`, { method: 'DELETE' }),
  run: (id: number) => request<RunFull>(`/runs/${id}`),
  diff: (from: number, to: number) => request<Diff>(`/runs/${from}/diff?to=${to}`),
  assert: (id: number, b: { attribute: string; value: string | number; comment: string }) =>
    request<{ run_id: number; version: number }>(`/buildings/${id}/assertions`, { method: 'POST', body: JSON.stringify(b) }),
  rerun: (id: number) => request<{ run_id: number }>(`/buildings/${id}/rerun`, { method: 'POST' }),
  favorite: (id: number, on: boolean) => request<void>(`/buildings/${id}/favorite`, { method: on ? 'PUT' : 'DELETE' }),
  media: (id: number) => request<Blob>(`/media/${id}`),
  report: (runId: number) => request<Blob>(`/runs/${runId}/report.pdf`),
  showcase: () => request<ShowcaseItem[]>('/showcase'),
  example: (slug: string) => request<ShowcaseDetail>(`/showcase/${slug}`),
  site: (slug: string) => request<SitePlan>(`/showcase/${slug}/site`),
}
