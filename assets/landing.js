// Фото для hero: если положить assets/hero.jpg, оно заменит нарисованную сцену
(() => {
  const img = new Image();
  img.onload = () => document.querySelector('.hero')?.classList.add('has-photo');
  img.src = 'assets/hero.jpg';
})();

const MODULES = [
  { code: 'M0', name: 'Ingest', text: 'EXIF: GPS, дата, направление съёмки. Оценка качества снимка, дедупликация по perceptual hash.', src: ['локально'] },
  { code: 'M1', name: 'Классификация', text: 'Стиль и эпоха, несущая система, материал, этажность, видимая нерегулярность. Учитывает приоры из M2 и M3.', src: ['Vision API'] },
  { code: 'M2', name: 'Геолокация', text: 'Координаты, контур здания, адрес, теги building:levels и material. Запускает сейсмозону и среду.', src: ['OSM', 'Nominatim'] },
  { code: 'M3', name: 'Знания', text: 'Год, архитектор, серия, охранный статус. При найденной серии M1 пересчитывает тип конструкций.', src: ['Wikidata', 'Wikipedia', 'реестры'] },
  { code: 'M4', name: 'Реконструкция', text: 'Предварительная схема плана: сетка осей, ядро жёсткости, пролёты. Всегда с пометкой «предварительно».', src: ['типология'] },
  { code: 'M5', name: 'Сейсмика', text: 'Опасность площадки × класс уязвимости (EMS-98) + модификаторы нерегулярности → класс скрининга.', src: ['СП РК', 'EMS-98'] },
  { code: 'M6', name: 'Среда', text: 'Плотность и этажность квартала, транспорт, соцобъекты, озеленение, исторический контекст.', src: ['Overpass', 'PostGIS'], isNew: true },
  { code: 'M7', name: 'Чертежи', text: 'Оси, размеры, толщины стен из планов и разрезов. Сильнейшее свидетельство, после него идёт пересчёт M4 и M5.', src: ['OCR', 'Vision'], isNew: true },
];

const ROLES = [
  { id: 'student', name: 'Студент', title: 'Учебный разбор', text: 'Сначала свои гипотезы, затем ответ системы и сопоставление по каждому утверждению. Сравнение аналогов для курсовых.',
    flow: ['Задание', 'Мои гипотезы', 'Раскрыть ответ', 'Сопоставление', '?Комментарий преподавателя', 'Отчёт'],
    perm: ['свои объекты', 'матрица аналогов', 'учебный отчёт'] },
  { id: 'teacher', name: 'Преподаватель', title: 'Ведение курса', text: 'Задания из набора объектов, обязательные вкладки и рубрика. Комментарии прямо к утверждениям в работах студентов.',
    flow: ['Набор объектов', 'Рубрика', 'Выдать группе', 'Проверка работ', 'Оценка'],
    perm: ['задания', 'эталонные разборы', 'работы группы'] },
  { id: 'architect', name: 'Архитектор', title: 'Предпроектный аудит', text: 'Глубокий разбор, работа с конфликтами источников, догрузка чертежей и фиксация своих гипотез с понятным статусом.',
    flow: ['Фото', 'Глубокий разбор', '?Конфликт → чертёж', 'Пересчёт v2', 'Diff версий', 'Инженерный отчёт'],
    perm: ['чертежи', 'ручные утверждения', 'инженерный отчёт'] },
  { id: 'engineer', name: 'Инженер-конструктор', title: 'Конструктив и сейсмика', text: 'Редактирует факторы уязвимости и подтверждает конструктивные утверждения. После подтверждения зависимые модули пересчитываются.',
    flow: ['Сейсмический модуль', 'Факторы', 'Подтвердить / отклонить', 'Пересчёт M5', 'Отчёт'],
    perm: ['verified для конструктива', 'факторы риска'] },
  { id: 'urbanist', name: 'Урбанист', title: 'Среда и выборки', text: 'Коллекции по району, контекстный слой, площадной скрининг полигона и выгрузка датасетов.',
    flow: ['Полигон на карте', 'Здания OSM', 'Экспресс-скрининг', 'Тепловая карта', 'GeoJSON'],
    perm: ['площадной скрининг', 'CSV / GeoJSON'] },
  { id: 'verifier', name: 'Верификатор', title: 'Качество данных', text: 'Очередь конфликтов и спорных утверждений. Каждое решение — событие в журнале, после него идёт пересчёт.',
    flow: ['Очередь', 'Карточка утверждения', '?Запросить данные', 'Решение', 'Пересчёт'],
    perm: ['разрешение конфликтов', 'блокировка источников'] },
];

const arrow = '<svg width="16" height="10" viewBox="0 0 16 10" fill="none"><path d="M0 5h14M10 1l4 4-4 4" stroke="currentColor" stroke-width="1.4"/></svg>';

document.getElementById('modulesGrid').innerHTML = MODULES.map(m => `
  <article class="glass module reveal ${m.isNew ? 'new' : ''}">
    <span class="code">${m.code}${m.isNew ? ' · новый' : ''}</span>
    <h4>${m.name}</h4>
    <p>${m.text}</p>
    <div class="tags">${m.src.map(s => `<span class="chip src">${s}</span>`).join('')}</div>
  </article>`).join('');

const list = document.getElementById('roleList');
const panel = document.getElementById('rolePanel');
function showRole(id) {
  const r = ROLES.find(x => x.id === id);
  list.querySelectorAll('.role-btn').forEach(b => b.classList.toggle('is-active', b.dataset.id === id));
  panel.innerHTML = `
    <span class="eyebrow">${r.name}</span>
    <h3>${r.title}</h3>
    <p>${r.text}</p>
    <div class="flow">${r.flow.map((s, i) => {
      const branch = s.startsWith('?');
      return `${i ? `<span class="sep">${arrow}</span>` : ''}<span class="step ${branch ? 'branch' : ''}">${branch ? '↳ ' + s.slice(1) : s}</span>`;
    }).join('')}</div>
    <div class="eyebrow" style="margin-bottom:10px">Ключевые права</div>
    <div class="perm">${r.perm.map(p => `<span class="chip">${p}</span>`).join('')}</div>
    <div style="margin-top:28px"><a class="btn" href="app.html#hub?role=${r.id}">Войти как «${r.name}» <span class="btn-ic">${arrow}</span></a></div>`;
}
list.innerHTML = ROLES.map(r => `<button class="role-btn" data-id="${r.id}">${r.name}<span>${arrow}</span></button>`).join('');
list.addEventListener('click', e => { const b = e.target.closest('.role-btn'); if (b) showRole(b.dataset.id); });
showRole('architect');

// Появление при скролле
const io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } }), { threshold: .12 });
document.querySelectorAll('.reveal').forEach(el => io.observe(el));

// Активный пункт меню
const links = [...document.querySelectorAll('.nav-links .pill')];
addEventListener('scroll', () => {
  let cur = '#top';
  ['#platform', '#modules', '#roles', '#method'].forEach(id => { const s = document.querySelector(id); if (s && s.getBoundingClientRect().top < innerHeight * .4) cur = id; });
  links.forEach(l => l.classList.toggle('is-active', l.getAttribute('href') === cur));
}, { passive: true });
