/** Фото Wikimedia Commons через наш сервер (/api/img/wm): Wikimedia ограничивает горячие ссылки (HTTP 429),
 *  поэтому сервер скачивает каждую картинку один раз, хранит копию и отдаёт её сам.
 *  Ширины — стандартные ширины превью Wikimedia; 1280 — для крупных фото на странице объекта и на главной. */
export type ThumbWidth = 330 | 500 | 960 | 1280

const COMMONS = /^https:\/\/upload\.wikimedia\.org\/wikipedia\/commons\//

export function thumb(url: string | null | undefined, width: ThumbWidth = 500): string {
  if (!url) return ''
  if (!COMMONS.test(url)) return url  // свои загрузки и прочие адреса — как есть
  return `/api/img/wm?w=${width}&u=${encodeURIComponent(url.split('?')[0])}`
}
