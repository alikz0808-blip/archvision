import { useRef, useState } from 'react'

// Компьютерное зрение прямо в браузере: нейросеть CLIP (OpenAI, 2021) сравнивает фото с текстовыми описаниями
// и без дообучения («zero-shot») выбирает самое похожее. Фото никуда не отправляется — модель работает на устройстве.
const LIB = 'https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.0.2'
const MODEL = 'Xenova/clip-vit-base-patch32'

// Каждый класс описан несколькими фразами («ансамбль подсказок»): вероятности фраз одного класса складываются.
// Так устойчивее — например, собор и жилой дом из камня выглядят по-разному.
const CLASSES: { code: string; ru: string; prompts: string[] }[] = [
  { code: 'panel', ru: 'Сборные ж/б панели', prompts: ['a soviet prefabricated concrete panel apartment block', 'a grey panel housing block with many identical windows'] },
  { code: 'reinforced_concrete', ru: 'Монолитный железобетон', prompts: ['a modern reinforced concrete building', 'a concrete office building'] },
  { code: 'brick', ru: 'Кирпич', prompts: ['a red brick building', 'a brick house', 'a brick church'] },
  { code: 'stone', ru: 'Камень', prompts: ['a stone cathedral', 'a stone masonry building', 'an old stone castle'] },
  { code: 'wood', ru: 'Дерево', prompts: ['a wooden church', 'a log house made of timber', 'a traditional wooden temple'] },
  { code: 'steel', ru: 'Металл и стекло', prompts: ['a glass and steel skyscraper', 'a steel tower', 'a modern glass facade'] },
  { code: 'adobe', ru: 'Саман / глина', prompts: ['a mud brick adobe building', 'a clay fortress'] },
  { code: '', ru: 'Не похоже на здание', prompts: ['a person', 'food', 'an animal', 'a car', 'a document'] },
]
const LABELS = CLASSES.flatMap(c => c.prompts.map(p => ({ cls: c, text: `a photo of ${p}` })))

type Result = { code: string; ru: string; p: number }[]
type Classifier = (img: string, labels: string[]) => Promise<{ label: string; score: number }[]>
let classifier: Promise<Classifier> | null = null

async function load(onProgress: (pct: number) => void): Promise<Classifier> {
  const tf = await import(/* @vite-ignore */ LIB)
  const files: Record<string, { loaded: number; total: number }> = {}
  return tf.pipeline('zero-shot-image-classification', MODEL, {
    dtype: 'fp16',  // q8 вдвое легче, но на фасадах заметно ошибается (проверено на фото каталога)
    progress_callback: (e: { status: string; file?: string; loaded?: number; total?: number }) => {
      if (e.status === 'progress' && e.file && e.total) {
        files[e.file] = { loaded: e.loaded ?? 0, total: e.total }
        const all = Object.values(files)
        onProgress(all.reduce((s, f) => s + f.loaded, 0) / all.reduce((s, f) => s + f.total, 0))
      }
    },
  })
}

export default function PhotoMaterial({ onPick }: { onPick: (code: string) => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [img, setImg] = useState<string | null>(null)
  const [res, setRes] = useState<Result | null>(null)
  const [stage, setStage] = useState<'' | 'load' | 'run'>('')
  const [pct, setPct] = useState(0)
  const [err, setErr] = useState('')

  const run = async (file: File) => {
    const url = URL.createObjectURL(file)
    setImg(url); setRes(null); setErr('')
    try {
      if (!classifier) { setStage('load'); classifier = load(setPct) }
      const clf = await classifier.catch(e => { classifier = null; throw e })
      setStage('run')
      const out = await clf(url, LABELS.map(l => l.text))
      const sum = new Map<(typeof CLASSES)[number], number>()
      for (const o of out) { const c = LABELS.find(l => l.text === o.label)!.cls; sum.set(c, (sum.get(c) ?? 0) + o.score) }
      setRes([...sum].map(([c, p]) => ({ code: c.code, ru: c.ru, p })).sort((a, b) => b.p - a.p))
    } catch (e) {
      setErr(`Не удалось запустить нейросеть: ${(e as Error).message}. Нужен современный браузер и интернет для первой загрузки модели.`)
    } finally { setStage('') }
  }

  const top = res?.[0]
  return (
    <div className="panel photo-ai">
      <h3>Материал по фото <span className="mono" style={{ fontSize: 12, color: 'var(--ink-2)' }}>· нейросеть CLIP</span></h3>
      <p className="sub" style={{ margin: 0 }}>Сфотографируйте фасад или загрузите снимок — нейросеть определит материал стен. Она работает прямо в браузере: фото никуда не отправляется. Первый запуск скачивает модель (≈300 МБ, лучше по Wi-Fi), дальше она берётся из кэша браузера.</p>
      <input ref={input} type="file" accept="image/*" capture="environment" hidden
        onChange={e => { const f = e.target.files?.[0]; if (f) run(f); e.target.value = '' }} />
      <div className="photo-ai-row">
        {img && <img src={img} alt="Загруженный фасад" />}
        <div style={{ flex: 1, minWidth: 0 }}>
          {stage === 'load' && <div className="prob" style={{ gridTemplateColumns: '1fr 48px' }}><span className="track"><i style={{ width: `${pct * 100}%`, background: 'var(--accent)' }} /></span><span className="mono">{Math.round(pct * 100)}%</span></div>}
          {stage === 'load' && <p className="sub">Загрузка нейросети…</p>}
          {stage === 'run' && <p className="sub">Распознаю…</p>}
          {res && res.slice(0, 3).map(r => <div key={r.ru} className="prob"><span>{r.ru}</span>
            <span className="track"><i style={{ width: `${r.p * 100}%`, background: r.code ? 'var(--ink)' : '#c3beb5' }} /></span>
            <span className="mono">{Math.round(r.p * 100)}%</span></div>)}
          {top && (top.code
            ? <p className="sub">{top.p < 0.4 ? 'Нейросеть не уверена — проверьте глазами. ' : ''}Подставьте материал в форму, и оценка пересчитается с ним.</p>
            : <p className="sub">На снимке не видно здания — попробуйте другой ракурс.</p>)}
          {err && <p className="sub" style={{ color: 'var(--bad, #b3401c)' }}>{err}</p>}
        </div>
      </div>
      <div className="row-actions">
        <button type="button" className="btn ghost" disabled={!!stage} onClick={() => input.current?.click()}>{img ? 'Другое фото' : 'Загрузить фото фасада'}</button>
        {top?.code && <button type="button" className="btn" onClick={() => onPick(top.code)}>Подставить: {top.ru}</button>}
      </div>
    </div>
  )
}
