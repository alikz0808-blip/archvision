/** Уменьшенная копия изображения Wikimedia (стандартные ширины превью: 330, 500, 960, 1280, 1920).
 *  Для каталога и карточек не нужен оригинал в 1920 px — превью грузится в разы быстрее. */
export function thumb(url: string | null | undefined, width: 330 | 500 | 960 | 1280 = 500): string {
  if (!url) return ''
  if (url.includes('/thumb/')) return url.replace(/\/(\d+)px-([^/]+)$/, `/${width}px-$2`)
  const m = url.match(/^(https:\/\/upload\.wikimedia\.org\/wikipedia\/commons)\/([0-9a-f])\/([0-9a-f]{2})\/([^/]+)$/)
  if (m && !/\.svg$/i.test(m[4])) return `${m[1]}/thumb/${m[2]}/${m[3]}/${m[4]}/${width}px-${m[4]}`
  return url
}
