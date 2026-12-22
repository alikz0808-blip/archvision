// Тонкий клиент к FastAPI. Токен хранится в localStorage.
export type Role = 'student' | 'architect' | 'editor' | 'admin'
export interface User { id: number; email: string; name: string; role: Role; role_label: string; permissions: string[] }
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
  hazard: { status?: string; intensity?: number; place?: string; source?: string; distance_km?: number; score?: number; note?: string; v?: number; mean_damage?: number; index?: number }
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

// ---------- Каталог ----------
export interface Photo { id?: number; kind?: string; file: string | null; url: string; page: string | null; w: number | null; h: number | null; author: string | null; license: string | null; license_url?: string | null }
export interface Ref { id: number; name: string }
export interface ShowcaseItem {
  id: number; slug: string; status: string; name_ru: string; name_en: string | null; city: string | null; country: string | null
  architects: string[]; styles: string[]; year: number | null; height_m: number | null; structural_system: string | null
  structural_label: string | null; overall_confidence: number; photo: Photo | null; risk_tier: string
  vulnerability_class: string | null; coords: { lat: number; lon: number }; era?: string | null
}
export interface ShowcaseEvidence {
  source_kind: string; source_title: string; reliability: number; module: string; value: unknown; value_label: string
  module_confidence: number; weight: number; excerpt: string
}
export interface ShowcaseClaim extends Omit<Claim, 'id' | 'evidence'> { evidence: ShowcaseEvidence[] }
export interface Footprint { id: string; name: string | null; area_m2: number; length_m: number; width_m: number; vertices: number; shape: string; contains_point: boolean }
export interface MLPrediction {
  group: string; label: string; probability: number; probabilities: Record<string, number>; knn_probabilities: Record<string, number>
  knn_group: string; contributions: { feature: string; label: string; value: number }[]; structural_system: string
  tree_probabilities?: Record<string, number>; tree_group?: string; tree_path?: string[]
  mlp_probabilities?: Record<string, number>; mlp_group?: string
  out_of_fold?: boolean; truth?: string | null; truth_label?: string; correct?: boolean | null; partial?: boolean; version: number; algorithm?: string
}
export interface Similar { slug: string; similarity: number; group: string; name_ru?: string; city?: string | null; year?: number | null; photo?: string | null }
export interface ShowcaseDetail {
  id: number; slug: string; qid: string | null; status: string; name_ru: string; name_full_ru: string; name_en: string | null
  city: string | null; country: string | null; coords: { lat: number; lon: number }; wiki_ru: string | null; extract_ru: string | null
  photos: Photo[]; plan: Photo | null; notes: string[]; architects: Ref[]; styles: Ref[]; year: number | null
  height_m: number | null; floors: number | null; materials: string[]; structural_system: string | null; era: string | null
  overall_confidence: number; weakest_attribute: string | null; claims: ShowcaseClaim[]; footprint: Footprint | null; risk: Risk
  sources: { wikidata: string | null; osm_license: string; osm_retrieved: string | null }
  ml?: MLPrediction; similar?: Similar[]; can_edit: boolean
}
export interface SiteFeature { id: string; k: string; name: string | null; levels: string | null; geom: [number, number][] }
export interface SitePlan { bbox: number[]; center: [number, number]; features: SiteFeature[]; retrieved: string; license: string }
export interface CatalogResult {
  total: number; count: number; items: ShowcaseItem[]
  facets: { countries: [string, number][]; structures: [string, string, number][]; eras: [string, string, number][];
    vclasses: [string, number][]; styles: [number, string][]; architects: [number, string][] }
}
export interface MapPoint { slug: string; name_ru: string; city: string | null; year: number | null; lat: number; lon: number; tier: string; group: string | null; photo: string | null }
export interface TimelineItem { slug: string; name_ru: string; year: number; city: string | null; country: string | null; era: string; group: string | null; architects: string[]; photo: string | null }
export interface CompareItem extends ShowcaseItem {
  floors: number | null; footprint: Footprint | null; risk: Risk; claims_total: number; facts: number; materials: string[]; building_type: string | null
}
export interface Stats {
  objects: number; claims: number; facts_share: number; avg_confidence: number
  by_structure: [string, number][]; by_era: [string, number][]; by_country: [string, number][]; by_vclass: [string, number][]
  by_tier: [string, number][]; by_source: [string, number][]; top_architects: [string, number][]
  tallest: { slug: string; name: string; height: number }[]
}
export interface CollectionT {
  id: number; title: string; description: string; is_public: boolean; count: number; created_at: string; user_id: number
  slugs?: string[]; items?: { slug: string; name_ru: string; city: string | null; year: number | null; note: string; photo: string | null }[]
}
export interface Vocab { structural_systems: Record<string, string>; building_types: Record<string, string>; groups: Record<string, string>; eras: [string, string][]; editable_fields: string[] }
export interface Zone { id: number; place: string; lat: number; lon: number; radius_km: number; intensity: number; source_code: string; reliability: number; note: string }
export interface MLMetrics {
  classes: string[]; class_labels: Record<string, string>; k_folds: number; class_counts: Record<string, number>
  logreg: ModelScore; knn: ModelScore; baseline: ModelScore; train_accuracy_logreg: number
  loss_history: { epoch: number; loss: number }[]; importance: { feature: string; label: string; weight: number }[]
  weights: Record<string, Record<string, number>>; train_seconds: number
  tree?: ModelScore; mlp?: ModelScore; comparison?: AlgoRow[]; tree_structure?: TreeNode; tree_depth?: number; tree_leaves?: number
  mlp_loss_history?: { epoch: number; loss: number }[]; mlp_hidden?: number
}
export interface ClusterResult {
  k: number; best_k: number; default_k: number; explained: number[]; silhouette: number; purity: number
  curve: { k: number; inertia: number; silhouette: number; purity: number }[]
  loadings: { label: string; weight: number }[][]
  clusters: { id: number; size: number; dominant: string | null; composition: Record<string, number>; median_year: number | null
    traits: { feature: string; label: string; z: number }[]; members: string[] }[]
  points: { slug: string; name: string; city: string | null; year: number | null; photo: string | null; group: string | null; cluster: number; x: number; y: number }[]
}
export interface CurvePoint { n: number; logreg: number; knn: number; baseline: number; logreg_min: number; logreg_max: number }
export interface ActiveLearningT {
  version: number
  unlabeled: { id: number; slug: string; name: string; city: string | null; year: number | null; photo: string | null; entropy: number; margin: number
    top: { group: string; label: string; p: number }[]; votes: Record<string, string | null> }[]
  disputes: { id: number; slug: string; name: string; label: string; label_ru: string; predicted: string; predicted_ru: string; p: number
    agree: number; structural_system: string | null; note: string | null }[]
  history: { version: number; n: number; accuracy: number; trained_at: string }[]
}
export interface Criterion { key: string; title: string; value: string; impact: 'raises' | 'lowers' | 'neutral' | 'unknown'; confidence: number; source: string; explanation: string }
export interface Assessment {
  id: number; osm_id: string; name: string | null; address: string | null; center: { lat: number; lon: number }
  footprint: [number, number][]; tags: Record<string, string>; area_m2: number; dims: number[]; levels: number | null
  height_m: number | null; year: number | null; criteria: Criterion[]
  risk: { tier: string; tier_label: string; index: number | null; vulnerability_class: string | null; confidence: number; hazard?: { v?: number; mean_damage?: number; intensity?: number }; factors: { code: string; note: string }[]; missing: string[]; what_if?: WhatIfT | null; mixture?: Record<string, number> | null }
  ml: { group: string; label: string; probability: number; probabilities: Record<string, number>; knn_group?: string; tree_group?: string; mlp_group?: string; domain_note?: string | null } | null
  similar: { slug: string; similarity: number; group: string; name_ru?: string }[]; claims: ShowcaseClaim[]; overrides?: Record<string, unknown>
}
export interface RecentAssessment { id: number; osm_id: string; name: string | null; address: string | null; lat: number; lon: number; tier: string; risk_index: number | null }
export interface AtlasBlock { buildings: number; tiers: Record<string, number>; high_share: number; risk_share: number; avg_index: number; groups: Record<string, number>
  residents: number; residents_high: number; residents_risk: number; with_levels: number; levels_ai?: number; avg_model_conf: number; pounding: number }
export interface AtlasSummary {
  meta: { city: string; built: string; hazard_intensity: number; districts: string[]; source: string; assumptions: { m2_per_person: number; living_share: number; persons_per_house: number }
    population?: { official: number; source: string; estimated_raw: number; factor: number } }
  city: AtlasBlock; districts: (AtlasBlock & { name: string })[]
}
export interface AtlasCell { lat: number; lon: number; n: number; ix: number; high: number; risk: number; res: number }
export interface AtlasBuilding { lat: number; lon: number; t: number; ix: number; lv: number; lf?: number; g: string; gp: number; vc: string; pd: number }
export interface AlgoRow { key: string; name: string; accuracy: number; macro_f1: number; train_accuracy: number | null; cv_seconds: number; interpretable: string }
export interface TreeNode {
  n: number; gini: number; counts: Record<string, number>; majority: string
  question?: string; left_label?: string; right_label?: string; left?: TreeNode; right?: TreeNode
}
export interface ModelScore { accuracy: number; macro_f1: number; confusion: number[][]; per_class: Record<string, { precision: number; recall: number; f1: number; support: number }> }
export interface MLVersion { id: number; version: number; algorithm: string; n_samples: number; active: boolean; trained_at: string; accuracy: number; macro_f1: number; knn_accuracy: number; baseline_accuracy: number }
export interface MLStatus {
  active: (MLVersion & { metrics: MLMetrics; predictions: { slug: string; name: string; label: string; logreg: string; logreg_p: number; knn: string; knn_p: number; tree?: string; mlp?: string }[] }) | null
  versions: MLVersion[]; groups: Record<string, string>; features: { key: string; label: string }[]; min_samples: number; available_samples: number
}
export interface AdminObjectRow {
  id: number; slug: string; name_ru: string; city: string | null; country: string | null; year: number | null; status: string
  qid: string | null; structural_system: string | null; photos: number; has_plan: boolean; site_features: number
  pending_suggestions: number; updated_at: string; photo: string | null
}
export interface AdminObject {
  id: number; slug: string; qid: string | null; status: string; name_ru: string; name_full_ru: string | null; name_en: string | null
  city: string | null; country: string | null; lat: number; lon: number; year: number | null; height_m: number | null; floors: number | null
  structural_system: string | null; structural_note: string | null; building_type: string | null; materials: string[]; heritage: string[]
  notes: string[]; extract_ru: string | null; wiki_ru: string | null; field_sources: Record<string, string>; architects: string[]; styles: string[]
  photos: { id: number; kind: string; url: string; page: string | null; author: string | null; license: string | null; position: number }[]
  site: { features: number; retrieved: string | null }
}
export interface SuggestionRow {
  id: number; object_id: number; slug: string; object: string; field: string; value: unknown; current: unknown; comment: string
  status: string; author: string; author_role: string; created_at: string; review_comment: string
}
export interface AuditRow { id: number; actor: string; action: string; entity: string; entity_id: string | null; payload: Record<string, unknown>; at: string }
export interface AdminUser { id: number; email: string; name: string; role: Role; role_label: string; created_at: string }
export type Filters = Partial<Record<'q' | 'style' | 'architect' | 'country' | 'structure' | 'vclass' | 'era' | 'tier' | 'sort', string>>
export const qs = (f: Filters) => { const p = new URLSearchParams(); Object.entries(f).forEach(([k, v]) => v && p.set(k, v)); const s = p.toString(); return s ? `?${s}` : '' }

const TOKEN_KEY = 'archvision-token'
export const token = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string | null) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY)),
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

/** Сообщения валидации сервера (pydantic) приходят по-английски — переводим частые. */
function ruMsg(m: string) {
  m = m.replace(/^Value error, /, '')
  let r = m.match(/at least (\d+) characters?/)
  if (r) return `Слишком коротко: нужно не меньше ${r[1]} символов`
  r = m.match(/at most (\d+) characters?/)
  if (r) return `Слишком длинно: не больше ${r[1]} символов`
  if (/Field required/.test(m)) return 'Заполните обязательное поле'
  if (/Input should be/.test(m)) return 'Выберите значение из списка'
  return m
}

// Бесплатный сервер засыпает без посетителей: первый ответ может идти до минуты. Сообщаем об этом странице
// и повторяем запросы на чтение, если сервер ещё не поднялся (502–504 или обрыв связи).
const waiting = new Set<symbol>()
const notify = () => window.dispatchEvent(new CustomEvent('archvision-wait', { detail: waiting.size > 0 }))
const RETRY_DELAYS = [2000, 4000, 8000, 12000, 15000]

async function fetchAwake(url: string, init: RequestInit): Promise<Response> {
  const key = Symbol()
  const timer = window.setTimeout(() => { waiting.add(key); notify() }, 4000)
  const canRetry = !init.method || init.method === 'GET'
  try {
    for (let i = 0; ; i++) {
      const last = !canRetry || i >= RETRY_DELAYS.length
      try {
        const res = await fetch(url, init)
        if (last || ![502, 503, 504].includes(res.status)) return res
      } catch (e) { if (last || init.signal?.aborted) throw e }
      await new Promise(r => setTimeout(r, RETRY_DELAYS[i]))
    }
  } finally { window.clearTimeout(timer); if (waiting.delete(key)) notify() }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const t = token.get()
  if (t) headers.set('Authorization', `Bearer ${t}`)
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  const res = await fetchAwake(`/api${path}`, { ...init, headers })
  if (res.status === 401 && t) { token.set(null); window.dispatchEvent(new Event('archvision-logout')) }
  if (!res.ok) {
    let msg = `Ошибка ${res.status}`
    try {
      const body = await res.json()
      msg = typeof body.detail === 'string' ? body.detail : Array.isArray(body.detail) ? body.detail.map((d: { msg: string }) => ruMsg(d.msg)).join('; ') : msg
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
  // каталог
  catalog: (f: Filters = {}) => request<CatalogResult>(`/catalog${qs(f)}`),
  showcase: () => request<CatalogResult>('/catalog').then(r => r.items),
  example: (slug: string) => request<ShowcaseDetail>(`/catalog/${slug}`),
  site: (slug: string) => request<SitePlan>(`/catalog/${slug}/site`),
  askInfo: (slug: string) => request<{ mode: string; suggestions: string[] }>(`/catalog/${slug}/ask`),
  ask: (slug: string, question: string, history: { role: string; text: string }[]) =>
    request<{ answer: string; mode: string }>(`/catalog/${slug}/ask`, { method: 'POST', body: JSON.stringify({ question, history }) }),
  objectPdf: (slug: string) => request<Blob>(`/catalog/${slug}/report.pdf`),
  csv: (f: Filters) => request<Blob>(`/catalog/export.csv${qs(f)}`),
  map: () => request<MapPoint[]>('/catalog/map'),
  timeline: () => request<TimelineItem[]>('/catalog/timeline'),
  stats: () => request<Stats>('/catalog/stats'),
  compare: (slugs: string[]) => request<CompareItem[]>(`/compare?slugs=${slugs.join(',')}`),
  vocab: () => request<Vocab>('/meta/vocab'),
  zones: () => request<Zone[]>('/zones'),
  suggest: (slug: string, b: { field: string; value: unknown; comment: string }) =>
    request<{ id: number }>(`/catalog/${slug}/suggestions`, { method: 'POST', body: JSON.stringify(b) }),
  mySuggestions: () => request<{ id: number; object: string; slug: string; field: string; value: unknown; status: string; review_comment: string; created_at: string }[]>('/me/suggestions'),
  // коллекции
  collections: () => request<CollectionT[]>('/collections'),
  collection: (id: number) => request<CollectionT>(`/collections/${id}`),
  createCollection: (b: { title: string; description?: string; is_public?: boolean }) => request<CollectionT>('/collections', { method: 'POST', body: JSON.stringify(b) }),
  updateCollection: (id: number, b: { title: string; description: string; is_public: boolean }) => request<CollectionT>(`/collections/${id}`, { method: 'PUT', body: JSON.stringify(b) }),
  deleteCollection: (id: number) => request<void>(`/collections/${id}`, { method: 'DELETE' }),
  addToCollection: (id: number, slug: string) => request<CollectionT>(`/collections/${id}/items/${slug}`, { method: 'PUT' }),
  removeFromCollection: (id: number, slug: string) => request<CollectionT>(`/collections/${id}/items/${slug}`, { method: 'DELETE' }),
  // ML
  clusters: (k?: number) => request<ClusterResult>(`/ml/clusters${k ? `?k=${k}` : ''}`),
  activeLearning: () => request<ActiveLearningT>('/ml/active-learning'),
  mlAnomalies: () => request<AnomaliesT>('/ml/anomalies'),
  mlRegression: () => request<RegressionT>('/ml/regression'),
  learningCurve: () => request<{ points: CurvePoint[]; total: number }>('/ml/learning-curve'),
  assess: (lat: number, lon: number, overrides?: Record<string, unknown>) => request<Assessment>('/assess', { method: 'POST', body: JSON.stringify({ lat, lon, overrides }) }),
  recentAssessments: () => request<RecentAssessment[]>('/assess/recent'),
  mapsConfig: () => request<{ google_maps_key: string | null }>('/config/maps'),
  atlasSummary: () => request<AtlasSummary>('/atlas/summary'),
  atlasGrid: () => request<AtlasCell[]>('/atlas/grid'),
  atlasDistricts: () => request<Record<string, number[][][]>>('/atlas/districts'),
  atlasBuildings: (s: number, w: number, n: number, e: number) => request<{ total: number; shown: number; items: AtlasBuilding[] }>(`/atlas/buildings?s=${s}&w=${w}&n=${n}&e=${e}`),
  mlStatus: () => request<MLStatus>('/ml/status'),
  mlTrain: () => request<MLVersion>('/ml/train', { method: 'POST' }),
  mlActivate: (id: number) => request<void>(`/ml/models/${id}/activate`, { method: 'POST' }),
  mlPredict: (b: Record<string, unknown>) => request<MLPrediction & { similar: Similar[] }>('/ml/predict', { method: 'POST', body: JSON.stringify(b) }),
  // админка
  adminOverview: () => request<{ objects: number; published: number; drafts: number; without_structure: number; without_photo: number; pending_suggestions: number; users: number; zones: number }>('/admin/overview'),
  adminObjects: () => request<AdminObjectRow[]>('/admin/objects'),
  adminObject: (id: number) => request<AdminObject>(`/admin/objects/${id}`),
  adminCreate: (b: Record<string, unknown>) => request<{ id: number; slug: string; site: string | null }>('/admin/objects', { method: 'POST', body: JSON.stringify(b) }),
  adminUpdate: (id: number, changes: Record<string, unknown>) => request<{ fields: string[] }>(`/admin/objects/${id}`, { method: 'PUT', body: JSON.stringify({ changes }) }),
  adminStatus: (id: number, status: 'draft' | 'published') => request<void>(`/admin/objects/${id}/status/${status}`, { method: 'POST' }),
  adminDelete: (id: number) => request<void>(`/admin/objects/${id}`, { method: 'DELETE' }),
  adminSite: (id: number) => request<{ features: number; retrieved: string }>(`/admin/objects/${id}/site-plan`, { method: 'POST' }),
  adminAddPhoto: (id: number, b: Record<string, unknown>) => request<void>(`/admin/objects/${id}/photos`, { method: 'POST', body: JSON.stringify(b) }),
  adminMainPhoto: (pid: number) => request<void>(`/admin/photos/${pid}/main`, { method: 'POST' }),
  adminDeletePhoto: (pid: number) => request<void>(`/admin/photos/${pid}`, { method: 'DELETE' }),
  adminSuggestions: (status = 'pending') => request<SuggestionRow[]>(`/admin/suggestions?status=${status}`),
  adminReview: (id: number, decision: 'approve' | 'reject', comment: string) => request<void>(`/admin/suggestions/${id}/${decision}`, { method: 'POST', body: JSON.stringify({ comment }) }),
  adminAudit: () => request<AuditRow[]>('/admin/audit?limit=200'),
  adminAddZone: (b: Record<string, unknown>) => request<void>('/admin/zones', { method: 'POST', body: JSON.stringify(b) }),
  adminDeleteZone: (id: number) => request<void>(`/admin/zones/${id}`, { method: 'DELETE' }),
  adminUsers: () => request<AdminUser[]>('/admin/users'),
  adminSetRole: (id: number, role: Role) => request<void>(`/admin/users/${id}/role`, { method: 'PUT', body: JSON.stringify({ role }) }),
  adminExport: () => request<unknown[]>('/admin/export.json'),
}

export const can = (u: User | null, perm: string) => !!u && u.permissions?.includes(perm)

export function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 30_000)
}

export interface WhatIfT {
  system: string; year: number | null
  years: { year: number; index: number }[]
  floors: { floors: number; index: number }[]
  systems: { system: string; index: number }[]
}

export interface AnomalyItem {
  slug: string; name: string; city: string | null; year: number | null; photo: string | null
  d2: number; outlier: boolean; score: number
  why: { label: string; z: number; share: number }[]
  issues: { code: string; severity: 'error' | 'check'; text: string }[]
}
export interface AnomaliesT { n: number; threshold: number; outliers: number; with_issues: number; items: AnomalyItem[]; distribution: number[]; dims: string[] }
export interface RegMetric { mae: number; median_ae: number; r2: number; within: number }
export interface RegressionT {
  target: string; n: number; k_folds: number; knn_k: number
  metrics: Record<'knn' | 'ridge' | 'baseline', RegMetric>
  comparison: ({ key: string; name: string } & RegMetric)[]
  importance: { label: string; weight: number }[]
  examples: { building: string | null; area: number; truth: number; predicted: number }[]
}
