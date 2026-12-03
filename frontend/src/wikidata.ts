// Импорт объекта из Wikidata, Википедии и Commons прямо в браузере (эти API разрешают CORS с origin=*).
const WD = 'https://www.wikidata.org/w/api.php?format=json&origin=*&'
const CM = 'https://commons.wikimedia.org/w/api.php?format=json&origin=*&'

export interface WdHit { id: string; label: string; description?: string }

export async function searchWikidata(q: string): Promise<WdHit[]> {
  if (q.trim().length < 2) return []
  const r = await fetch(`${WD}action=wbsearchentities&type=item&limit=8&language=ru&uselang=ru&search=${encodeURIComponent(q)}`)
  const j = await r.json()
  return (j.search ?? []).map((x: { id: string; label: string; description?: string }) => ({ id: x.id, label: x.label, description: x.description }))
}

type Snak = { mainsnak?: { datavalue?: { value: unknown } } }
const vals = (e: { claims: Record<string, Snak[]> }, p: string) => (e.claims[p] ?? []).map(c => c.mainsnak?.datavalue?.value).filter(Boolean) as unknown[]
const strip = (s?: string) => (s ?? '').replace(/<[^>]+>/g, '').trim()

async function labels(ids: string[]): Promise<Record<string, string>> {
  const out: Record<string, string> = {}
  for (let i = 0; i < ids.length; i += 45) {
    const j = await (await fetch(`${WD}action=wbgetentities&props=labels&languages=ru|en&ids=${ids.slice(i, i + 45).join('|')}`)).json()
    for (const [k, v] of Object.entries(j.entities as Record<string, { labels?: Record<string, { value: string }> }>))
      out[k] = v.labels?.ru?.value ?? v.labels?.en?.value ?? k
  }
  return out
}

export interface CommonsImage { file: string; url: string; page: string; w: number; h: number; author: string; license: string; license_url?: string }

export async function commonsInfo(files: string[]): Promise<Record<string, CommonsImage>> {
  const out: Record<string, CommonsImage> = {}
  if (!files.length) return out
  const j = await (await fetch(`${CM}action=query&prop=imageinfo&iiprop=url|extmetadata|size&iiurlwidth=1920&iiextmetadatafilter=Artist|LicenseShortName|LicenseUrl&titles=${encodeURIComponent(files.map(f => 'File:' + f).join('|'))}`)).json()
  for (const p of Object.values(j.query?.pages ?? {}) as { title: string; imageinfo?: { url: string; thumburl: string; descriptionurl: string; width: number; height: number; extmetadata?: Record<string, { value: string }> }[] }[]) {
    const ii = p.imageinfo?.[0]
    if (!ii) continue
    const m = ii.extmetadata ?? {}
    const file = p.title.replace(/^File:/, '')
    const thumb = (ii.width > 1920 ? ii.thumburl : ii.url).split('?')[0].replace('https://thumb.wikimedia.org/', 'https://upload.wikimedia.org/')
    out[file] = { file, url: thumb, page: ii.descriptionurl.split('?')[0], w: ii.width, h: ii.height,
      author: strip(m.Artist?.value).slice(0, 200), license: m.LicenseShortName?.value ?? '', license_url: m.LicenseUrl?.value }
  }
  return out
}

export interface ImportDraft {
  qid: string; name_ru: string; name_full_ru: string; name_en: string | null; city: string | null; country: string | null
  coords: { lat: number; lon: number } | null; year: number | null; height_m: number | null; floors: number | null
  architects: string[]; styles: string[]; materials: string[]; heritage: string[]; instance_of: string[]
  extract_ru: string | null; wiki_ru: string | null; photos: CommonsImage[]; plan: CommonsImage | null
}

const year = (t?: string) => { if (!t) return null; const m = t.match(/^([+-])(\d+)-/); return m ? (m[1] === '-' ? -1 : 1) * Number(m[2]) : null }

export async function loadEntity(qid: string): Promise<ImportDraft> {
  const j = await (await fetch(`${WD}action=wbgetentities&props=claims|sitelinks|labels&languages=ru|en&ids=${qid}`)).json()
  const e = j.entities[qid]
  const one = (p: string) => vals(e, p)[0] as Record<string, unknown> | string | undefined
  const ids = (p: string) => vals(e, p).map(v => (v as { id: string }).id)
  const refIds = [...ids('P84'), ...ids('P149'), ...ids('P186'), ...ids('P1435'), ...ids('P31'), ...ids('P17'), ...ids('P131')]
  const L = await labels([...new Set(refIds)])
  const coord = one('P625') as { latitude: number; longitude: number } | undefined
  const amount = (p: string) => { const v = one(p) as { amount?: string } | undefined; return v?.amount ? Number(v.amount) : null }
  const ruTitle = e.sitelinks?.ruwiki?.title as string | undefined
  let extract: string | null = null, wiki: string | null = null, wikiImage: string | null = null
  if (ruTitle) {
    try {
      const s = await (await fetch(`https://ru.wikipedia.org/api/rest_v1/page/summary/${encodeURIComponent(ruTitle.replace(/ /g, '_'))}`)).json()
      extract = s.extract ?? null; wiki = s.content_urls?.desktop?.page ?? null
      wikiImage = s.originalimage?.source ? decodeURIComponent(s.originalimage.source.split('/').pop()).split('?')[0].replace(/_/g, ' ').replace(/^\d+px-/, '') : null
    } catch { /* статьи может не быть */ }
  }
  const p18 = (one('P18') as string | undefined) ?? null
  const plan = (one('P3311') as string | undefined) ?? null
  const files = [p18, wikiImage, plan].filter(Boolean).map(f => (f as string).replace(/_/g, ' '))
  const info = await commonsInfo([...new Set(files)])
  const photos = [...new Set([p18, wikiImage].filter(Boolean).map(f => (f as string).replace(/_/g, ' ')))].map(f => info[f]).filter(Boolean)
  const inception = (one('P571') as { time?: string } | undefined)?.time
  const opening = (one('P1619') as { time?: string } | undefined)?.time
  return {
    qid, name_ru: e.labels?.ru?.value ?? e.labels?.en?.value ?? qid, name_full_ru: e.labels?.ru?.value ?? '',
    name_en: e.labels?.en?.value ?? null, city: ids('P131').map(i => L[i])[0] ?? null, country: ids('P17').map(i => L[i])[0] ?? null,
    coords: coord ? { lat: coord.latitude, lon: coord.longitude } : null, year: year(inception) ?? year(opening),
    height_m: amount('P2048'), floors: amount('P1101'),
    architects: ids('P84').map(i => L[i]).filter(Boolean), styles: ids('P149').map(i => L[i]).filter(Boolean),
    materials: ids('P186').map(i => L[i]).filter(Boolean), heritage: ids('P1435').map(i => L[i]).filter(Boolean),
    instance_of: ids('P31').map(i => L[i]).filter(Boolean), extract_ru: extract, wiki_ru: wiki, photos,
    plan: plan ? info[plan.replace(/_/g, ' ')] ?? null : null,
  }
}
