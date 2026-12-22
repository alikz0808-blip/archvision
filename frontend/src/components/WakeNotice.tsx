import { useEffect, useState } from 'react'

/** Плашка «сервер просыпается»: видна, пока какой-то запрос ждёт ответа дольше 4 секунд. */
export default function WakeNotice() {
  const [on, setOn] = useState(false)
  useEffect(() => {
    const h = (e: Event) => setOn((e as CustomEvent<boolean>).detail)
    window.addEventListener('archvision-wait', h)
    return () => window.removeEventListener('archvision-wait', h)
  }, [])
  return <div role="status">{on && <div className="wake"><i aria-hidden="true" />
    <span><b>Загружаем данные</b> Если сервер спал, это может занять до минуты. Страница обновится сама.</span></div>}</div>
}
