/* STRATA — прототип рабочих пространств. Данные демонстрационные, бэкенд имитируется. */

// ---------------- Роли и права ----------------
const ROLES = {
  student:   { name: 'Студент',      perms: ['learn', 'compare'] },
  teacher:   { name: 'Преподаватель', perms: ['learn', 'compare', 'teach'] },
  architect: { name: 'Архитектор',   perms: ['compare', 'drawings', 'assert', 'export_eng'] },
  engineer:  { name: 'Инженер',      perms: ['compare', 'drawings', 'assert', 'verify_struct', 'export_eng'] },
  urbanist:  { name: 'Урбанист',     perms: ['compare', 'area', 'dataset'] },
  verifier:  { name: 'Верификатор',  perms: ['compare', 'drawings', 'verify', 'verify_struct'] },
};
const can = p => ROLES[state.role].perms.includes(p);

// ---------------- Источники и веса надёжности (раздел 3.3 документа) ----------------
const SOURCES = {
  exif:     { name: 'EXIF GPS',          r: 0.9 },
  vision:   { name: 'Vision (M1)',       r: 0.5 },
  osm:      { name: 'OSM',               r: 0.6 },
  wikidata: { name: 'Wikidata',          r: 0.7 },
  registry: { name: 'Реестр',            r: 0.8 },
  recon:    { name: 'Реконструкция M4',  r: 0.35 },
  zone:     { name: 'Карта ОСР',         r: 0.9 },
  drawing:  { name: 'Чертёж (M7)',       r: 0.85 },
  engineer: { name: 'Инженер',           r: 0.95 },
};

// ---------------- Демо-объект ----------------
const OBJ = {
  id: 'alm-012', name: 'Жилой дом №12, Алматы', type: 'Многоквартирный жилой', coords: '43.2381, 76.8892',
  runs: [
    { v: 1, trigger: 'initial', date: '28.11.2026 14:02', conf: 0.61, note: 'Глубокий разбор по фото' },
    { v: 2, trigger: 'claim_verified', date: '30.11.2026 10:15', conf: 0.74, note: 'Инженер подтвердил этажность, добавлен реестр' },
  ],
  claims: [
    { id: 'c1', attr: 'Несущая система', val: 'Монолитный ж/б каркас', conf: 0.82, status: 'fact', module: 'M1', ev: [['vision', 'каркас', 0.78], ['osm', 'concrete', 0.9], ['registry', 'монолитный каркас', 0.95]] },
    { id: 'c2', attr: 'Этажность', val: '9', conf: 0.96, status: 'verified', module: 'M1/M2', ev: [['osm', '9', 1], ['vision', '9', 0.85], ['engineer', '9', 1]] },
    { id: 'c3', attr: 'Год постройки', val: '1987 · 1991', conf: 0.48, status: 'conflict', module: 'M3', ev: [['wikidata', '1987', 0.9], ['registry', '1991', 0.85]] },
    { id: 'c4', attr: 'Стиль / эпоха', val: 'Поздний советский модернизм', conf: 0.71, status: 'hypothesis', module: 'M1', ev: [['vision', 'модернизм', 0.8], ['wikidata', '—', 0]] },
    { id: 'c5', attr: 'Форма плана', val: 'Г-образная', conf: 0.64, status: 'hypothesis', module: 'M1/M2', ev: [['vision', 'Г-образная', 0.7], ['osm', 'footprint L', 0.8]] },
    { id: 'c6', attr: 'Сетка осей', val: '6 × 6 м', conf: 0.35, status: 'hypothesis', module: 'M4', ev: [['recon', '6×6 по типологии', 1]] },
    { id: 'c7', attr: 'Гибкий первый этаж', val: 'Вероятно (витрины)', conf: 0.52, status: 'hypothesis', module: 'M1', ev: [['vision', 'остеклённый 1 этаж', 0.65]] },
    { id: 'c8', attr: 'Сейсмичность площадки', val: '9 баллов', conf: 0.9, status: 'fact', module: 'M5', ev: [['zone', '9 баллов', 1]] },
    { id: 'c9', attr: 'Координаты', val: '43.2381, 76.8892', conf: 0.95, status: 'fact', module: 'M2', ev: [['exif', 'GPS', 1], ['osm', 'way 4471…', 0.95]] },
  ],
};
const PIPE = [
  ['M0', 'Ingest', 'done'], ['M1', 'Классификация', 'done'], ['M2', 'Геолокация', 'done'], ['M3', 'Знания', 'done'],
  ['M4', 'Реконструкция', 'done'], ['M5', 'Сейсмика', 'done'], ['M6', 'Среда', 'done'], ['M7', 'Чертежи', 'skip'],
];

const state = {
  role: localStorage.getItem('strata-role') || 'architect',
  run: 2,
  drawingsUploaded: false,
  resolved: {},
  layers: { buildings: true, transport: true, social: true, green: true, seismic: false, radius: true },
  learnRevealed: false,
};

// ---------------- Утилиты ----------------
const $ = s => document.querySelector(s);
const ic = {
  hub: '<svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M3 9l7-6 7 6v8H3z"/><path d="M8 17v-5h4v5"/></svg>',
  studio: '<svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="3" y="3" width="6" height="6" rx="1.5"/><rect x="11" y="3" width="6" height="6" rx="1.5"/><rect x="3" y="11" width="6" height="6" rx="1.5"/><rect x="11" y="11" width="6" height="6" rx="1.5"/></svg>',
  compare: '<svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="3" y="3" width="14" height="14" rx="2"/><path d="M3 8h14M8 3v14"/></svg>',
  verify: '<svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M10 2l6 3v5c0 4-3 6.5-6 8-3-1.5-6-4-6-8V5z"/><path d="M7 10l2 2 4-4"/></svg>',
  projects: '<svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M2 5.5A1.5 1.5 0 013.5 4H8l2 2h6.5A1.5 1.5 0 0118 7.5v8a1.5 1.5 0 01-1.5 1.5h-13A1.5 1.5 0 012 15.5z"/></svg>',
  learn: '<svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M1 7l9-4 9 4-9 4z"/><path d="M5 9v4c0 1.5 2.5 3 5 3s5-1.5 5-3V9"/></svg>',
  area: '<svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M2 5l5-2 6 2 5-2v12l-5 2-6-2-5 2z"/><path d="M7 3v12M13 5v12"/></svg>',
  arrow: '<svg width="14" height="14" viewBox="0 0 14 14" fill="none"><path d="M1 7h12M8 2l5 5-5 5" stroke="currentColor" stroke-width="1.6"/></svg>',
  up: '<svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M8 13V3M3 8l5-5 5 5"/></svg>',
  plus: '<svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M9 3v12M3 9h12"/></svg>',
};
const STATUS = { fact: ['fact', 'факт'], hypothesis: ['hyp', 'гипотеза'], conflict: ['conflict', 'конфликт'], verified: ['verified', 'проверено'], rejected: ['src', 'отклонено'] };
const chip = s => `<span class="chip ${STATUS[s][0]}">${STATUS[s][1]}</span>`;
const confBar = v => `<div class="conf"><div class="conf-bar"><i style="width:${Math.round(v * 100)}%"></i></div>${v.toFixed(2)}</div>`;
const TIERS = [['Низкий', '#7f9a76'], ['Умеренный', '#c2a35a'], ['Повышенный', '#c47a45'], ['Высокий', '#a6452f']];
function toast(msg) { const t = $('#toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove('show'), 2800); }
const claim = id => OBJ.claims.find(c => c.id === id);
const curRun = () => OBJ.runs.find(r => r.v === state.run);

// Пересчёт достоверности по формуле: w = r·p, score = Σ logit(w) по значению
const logit = p => { p = Math.min(0.97, Math.max(0.03, p)); return Math.log(p / (1 - p)); };
function explain(c) {
  return c.ev.map(([s, v, p]) => { const w = SOURCES[s].r * p; return { s, v, p, w, l: p ? logit(w) : 0 }; });
}

// ---------------- SVG-иллюстрации ----------------
function buildingSVG() {
  let win = '';
  for (let f = 0; f < 9; f++) for (let i = 0; i < 8; i++) {
    const lit = (f * 7 + i * 3) % 5 === 0;
    win += `<rect x="${118 + i * 30}" y="${78 + f * 25}" width="20" height="15" fill="${lit ? '#f1d39d' : '#3c4148'}" opacity="${lit ? .9 : .85}"/>`;
  }
  let win2 = '';
  for (let f = 0; f < 9; f++) for (let i = 0; i < 4; i++) win2 += `<rect x="${372 + i * 26}" y="${92 + f * 23}" width="16" height="13" fill="${(f + i) % 4 === 0 ? '#e8c68e' : '#373b41'}"/>`;
  return `<svg viewBox="0 0 520 360" preserveAspectRatio="xMidYMid slice">
    <defs><linearGradient id="sk" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#c9b8a1"/><stop offset="1" stop-color="#e9dccb"/></linearGradient></defs>
    <rect width="520" height="360" fill="url(#sk)"/>
    <path d="M0 210 L60 150 L120 190 L190 120 L260 180 L330 130 L420 175 L520 140 V360 H0Z" fill="#b5a691" opacity=".55"/>
    <rect x="100" y="62" width="262" height="250" fill="#d8d2c8"/><rect x="100" y="62" width="262" height="10" fill="#a9a297"/>
    ${win}
    <rect x="362" y="80" width="120" height="232" fill="#cbc4b8"/>${win2}
    <rect x="100" y="290" width="262" height="22" fill="#2f3439"/><rect x="110" y="294" width="60" height="18" fill="#f1d39d" opacity=".75"/><rect x="190" y="294" width="60" height="18" fill="#f1d39d" opacity=".55"/>
    <rect x="0" y="312" width="520" height="48" fill="#8f8371"/><rect x="0" y="330" width="520" height="30" fill="#5f574b"/>
    <g fill="#55624b"><circle cx="40" cy="300" r="26"/><circle cx="70" cy="292" r="20"/><circle cx="500" cy="296" r="24"/></g>
  </svg>`;
}
function planSVG(confirmed) {
  const cells = []; const L = [[0,0],[1,0],[2,0],[3,0],[4,0],[0,1],[1,1],[2,1],[3,1],[4,1],[0,2],[1,2],[0,3],[1,3]];
  L.forEach(([x, y]) => cells.push(`<rect x="${60 + x * 70}" y="${40 + y * 70}" width="70" height="70" fill="${confirmed ? 'rgba(79,122,90,.06)' : 'rgba(139,106,78,.05)'}" stroke="#bfb2a2" stroke-dasharray="${confirmed ? '0' : '4 4'}"/>`));
  const cols = []; L.forEach(([x, y]) => { [[0,0],[1,0],[0,1],[1,1]].forEach(([a,b]) => cols.push(`${60 + (x + a) * 70},${40 + (y + b) * 70}`)); });
  const uniq = [...new Set(cols)].map(p => { const [x, y] = p.split(','); return `<rect x="${x - 5}" y="${y - 5}" width="10" height="10" fill="#2a2724"/>`; }).join('');
  const axX = [0,1,2,3,4,5].map(i => `<text x="${60 + i * 70}" y="26" text-anchor="middle" font-size="12" fill="#7a7169">${i + 1}</text>`).join('');
  const axY = ['А','Б','В','Г','Д'].map((t, i) => `<text x="36" y="${44 + i * 70}" font-size="12" fill="#7a7169">${t}</text>`).join('');
  return `<svg viewBox="0 0 470 360" width="100%">
    ${cells.join('')}${uniq}${axX}${axY}
    <rect x="200" y="110" width="70" height="70" fill="rgba(42,39,36,.85)"/><text x="235" y="150" text-anchor="middle" font-size="11" fill="#f4eee6">ядро</text>
    <text x="235" y="335" text-anchor="middle" font-size="13" font-weight="700" letter-spacing="3" fill="${confirmed ? '#4f7a5a' : '#b5643c'}" opacity=".85">${confirmed ? 'ПОДТВЕРЖДЕНО ЧЕРТЕЖОМ' : 'ПРЕДВАРИТЕЛЬНАЯ РЕКОНСТРУКЦИЯ'}</text>
  </svg>`;
}
function mapSVG() {
  const L = state.layers; let blocks = '';
  const rnd = (i) => (Math.sin(i * 12.9898) * 43758.5453) % 1;
  for (let gx = 0; gx < 7; gx++) for (let gy = 0; gy < 5; gy++) {
    const x = 30 + gx * 120, y = 30 + gy * 95;
    for (let k = 0; k < 3; k++) {
      const r = Math.abs(rnd(gx * 31 + gy * 7 + k));
      blocks += `<rect x="${x + 8 + k * 34}" y="${y + 10 + (k % 2) * 30}" width="${22 + r * 12}" height="${26 + r * 18}" rx="3" fill="hsl(30,${12 + r * 10}%,${62 - r * 18}%)"/>`;
    }
  }
  const green = `<g opacity=".9"><rect x="512" y="128" width="96" height="70" rx="10" fill="#b9c7a3"/><rect x="40" y="320" width="100" height="60" rx="10" fill="#b9c7a3"/><circle cx="740" cy="90" r="34" fill="#b9c7a3"/></g>`;
  const roads = `<g stroke="#fbf8f3" stroke-width="12"><line x1="0" y1="122" x2="900" y2="122"/><line x1="0" y1="312" x2="900" y2="312"/><line x1="268" y1="0" x2="268" y2="520"/><line x1="628" y1="0" x2="628" y2="520"/></g>`;
  const transport = `<g>${[[268,122],[628,312],[268,312],[628,122]].map(([x,y]) => `<circle cx="${x}" cy="${y}" r="9" fill="#2a2724"/><text x="${x}" y="${y + 4}" text-anchor="middle" font-size="10" fill="#fff" font-weight="700">B</text>`).join('')}<path d="M0 122 H900" stroke="#8b6a4e" stroke-width="3" stroke-dasharray="10 8"/></g>`;
  const social = `<g>${[[180,240,'Ш'],[700,240,'П'],[520,410,'Д']].map(([x,y,t]) => `<rect x="${x - 11}" y="${y - 11}" width="22" height="22" rx="7" fill="#b5643c"/><text x="${x}" y="${y + 4}" text-anchor="middle" font-size="11" fill="#fff" font-weight="700">${t}</text>`).join('')}</g>`;
  const seismic = `<path d="M0 0 H900 V520 H0Z" fill="rgba(166,69,47,.13)"/><path d="M0 380 C 300 300 600 460 900 360" stroke="#a6452f" stroke-width="2" stroke-dasharray="6 6" fill="none"/><text x="20" y="400" font-size="12" fill="#a6452f" font-weight="700">зона 9 баллов</text>`;
  const target = `<g><rect x="402" y="200" width="44" height="34" rx="3" fill="#2a2724"/><rect x="402" y="234" width="18" height="24" rx="3" fill="#2a2724"/><circle cx="424" cy="220" r="5" fill="#f4eee6"/></g>`;
  const radius = `<circle cx="424" cy="225" r="170" fill="none" stroke="#2a2724" stroke-width="1.5" stroke-dasharray="5 6"/><text x="424" y="48" text-anchor="middle" font-size="11" fill="#2a2724">500 м</text>`;
  return `<svg viewBox="0 0 900 520" preserveAspectRatio="xMidYMid slice">
    <rect width="900" height="520" fill="#ece4d8"/>${L.green ? green : ''}${roads}${L.buildings ? blocks : ''}${L.seismic ? seismic : ''}${L.transport ? transport : ''}${L.social ? social : ''}${L.radius ? radius : ''}${target}
  </svg>`;
}

// ---------------- Представления ----------------
const views = {};

views.hub = () => {
  const r = state.role;
  const greet = {
    student: ['Учебный', 'кабинет', 'Активное задание: «Сейсмическая уязвимость каркасных зданий» — срок 12 декабря.'],
    teacher: ['Курс', 'и группа', '24 студента · 2 активных задания · 9 работ ждут проверки.'],
    architect: ['Предпроектный', 'аудит', '3 объекта в работе · 1 конфликт источников требует решения.'],
    engineer: ['Конструктив', 'и риски', '4 конструктивных утверждения ждут подтверждения.'],
    urbanist: ['Среда', 'и выборки', 'Коллекция «Медеуский район» — 38 объектов, 6 с повышенным классом.'],
    verifier: ['Очередь', 'качества', '3 конфликта, 2 спорных утверждения, 1 жалоба на источник.'],
  }[r];
  const acts = [
    ['studio', 'Экспресс-осмотр', 'Фото → карточка за ~30 секунд', '#studio/overview'],
    ['studio', 'Глубокий разбор', 'Все модули, доказательства, версии', '#studio/overview'],
    ['compare', 'Матрица аналогов', 'Сравнить объекты по признакам', '#compare'],
    can('learn') ? ['learn', 'Учебное задание', 'Гипотезы → ответ системы → разбор', '#learn']
      : can('verify') || can('verify_struct') ? ['verify', 'Верификация', 'Конфликты и спорные утверждения', '#verify']
      : ['projects', 'Проекты и экспорт', 'Папки, команда, отчёты', '#projects'],
  ];
  const recent = [
    [OBJ.name, 'v2 · 30.11 · conf 0.74', 2],
    ['Школа, Бостандыкский р-н', 'v1 · 27.11 · conf 0.58', 1],
    ['Административное здание, 1972', 'v3 · 21.11 · conf 0.81', 3],
  ];
  return `
  <div class="view-title fade-in"><div><span class="eyebrow">Hub · ${ROLES[r].name}</span><h1>${greet[0]} <span class="script">${greet[1]}</span></h1></div>
    <a class="btn" href="#studio/drawings">Новый объект <span class="btn-ic">${ic.plus}</span></a></div>
  <p class="sub fade-in" style="margin:4px 0 0;font-size:15px;color:var(--ink-2)">${greet[2]}</p>
  <div class="grid g-4 fade-in">${acts.map(a => `<a class="glass action" href="${a[3]}"><span class="ic">${ic[a[0]]}</span><h4>${a[1]}</h4><p>${a[2]}</p></a>`).join('')}</div>
  <div class="grid g-main fade-in">
    <div class="glass card"><h3>Недавние объекты</h3>
      ${recent.map(o => `<a class="obj" href="#studio/overview"><div class="thumb">${buildingSVG()}</div><div><b>${o[0]}</b><span>${o[1]}</span></div><span class="tier"><i style="background:${TIERS[o[2]][1]}"></i>${TIERS[o[2]][0]}</span></a>`).join('')}
    </div>
    <div class="dark-card">
      <span class="eyebrow" style="color:rgba(244,238,230,.55)">Достоверность портфеля</span>
      <h3 style="font-family:var(--display);font-size:46px;margin:14px 0 4px">0.71</h3>
      <p class="sub">Среднее по 12 объектам. Главный источник неопределённости — несущая система без чертежей.</p>
      <div style="margin-top:24px;display:grid;gap:10px;font-size:13px">
        <div style="display:flex;justify-content:space-between"><span>Факты</span><b>64%</b></div>
        <div style="display:flex;justify-content:space-between"><span>Гипотезы</span><b>29%</b></div>
        <div style="display:flex;justify-content:space-between"><span>Конфликты</span><b>7%</b></div>
      </div>
      <a class="btn light" href="#verify" style="margin-top:26px">К очереди <span class="btn-ic">${ic.arrow}</span></a>
    </div>
  </div>`;
};

const TABS = [['overview', 'Сводка'], ['structure', 'Конструктив'], ['seismic', 'Сейсмика'], ['context', 'Контекст'], ['evidence', 'Доказательства'], ['drawings', 'Чертежи'], ['versions', 'Версии']];
function studioShell(tab, body) {
  const run = curRun();
  return `
  <div class="glass studio-head fade-in">
    <div><span class="eyebrow">Студия анализа объекта · ${OBJ.type}</span><h2>${OBJ.name}</h2></div>
    <div class="studio-meta">
      <select class="ver" id="verSel">${OBJ.runs.map(r => `<option value="${r.v}" ${r.v === state.run ? 'selected' : ''}>Версия v${r.v} · ${r.date.split(' ')[0]}</option>`).join('')}</select>
      <div class="big-conf"><div class="ring" style="--v:${Math.round(run.conf * 100)}"><span>${run.conf.toFixed(2)}</span></div>
        <div style="font-size:12px;line-height:1.4"><b>Достоверность</b><br><span style="color:var(--muted)">прогона v${run.v}</span></div></div>
      ${run.conf < 0.85 ? `<a class="btn" href="#studio/drawings" style="height:46px">Повысить точность <span class="btn-ic" style="width:32px;height:32px">${ic.up}</span></a>` : ''}
    </div>
  </div>
  <nav class="tabs fade-in">${TABS.map(([id, n]) => `<a href="#studio/${id}" class="${id === tab ? 'is-active' : ''}">${n}</a>`).join('')}</nav>
  <div class="fade-in" style="display:flex;flex-direction:column;gap:18px">${body}</div>`;
}

function claimsTable(list) {
  return `<table class="claims"><thead><tr><th>Атрибут</th><th>Значение</th><th>Достоверность</th><th>Статус</th><th>Источники</th></tr></thead><tbody>
    ${list.map(c => `<tr class="clickable" data-claim="${c.id}"><td style="color:var(--muted)">${c.attr}</td><td class="val">${c.val}</td><td style="width:170px">${confBar(c.conf)}</td><td>${chip(c.status)}</td>
      <td><div class="srcs">${c.ev.map(e => `<span class="chip src">${SOURCES[e[0]].name}</span>`).join('')}</div></td></tr>`).join('')}
  </tbody></table>`;
}

views.studio = (tab = 'overview') => {
  let body = '';
  const C = OBJ.claims;
  if (tab === 'overview') {
    const n = s => C.filter(c => c.status === s).length;
    const c3 = claim('c3');
    body = `
    <div class="grid g-main">
      <div class="photo">${buildingSVG()}<span class="chip badge" style="background:rgba(255,255,255,.85)">Фото · 4032×3024 · ракурс ЮВ</span>
        <span class="chip gps" style="background:rgba(29,27,25,.75);color:#f4eee6">EXIF GPS · ${OBJ.coords}</span></div>
      <div class="glass card">
        <h3>Конвейер прогона v${state.run}</h3>
        <div class="pipeline">${PIPE.map(([m, n2, st]) => {
          const s = m === 'M7' && state.drawingsUploaded ? 'done' : st;
          return `<div class="pnode ${s}"><b>${m}</b>${n2}<div class="st"><span class="dot"></span>${s === 'done' ? 'готово' : s === 'run' ? 'в работе' : 'нет данных'}</div></div>`;
        }).join('')}</div>
        <div style="display:flex;gap:8px;margin-top:18px;flex-wrap:wrap">
          <span class="chip fact">${n('fact')} факта</span><span class="chip verified">${n('verified')} проверено</span><span class="chip hyp">${n('hypothesis')} гипотез</span><span class="chip conflict">${n('conflict')} конфликт</span>
        </div>
        <p class="sub" style="margin-top:16px">Главный вклад в неопределённость: <b>сетка осей</b> (0.35) и <b>гибкий первый этаж</b> (0.52). Оба уточняются планом первого этажа.</p>
      </div>
    </div>
    ${c3.status === 'conflict' ? `<div class="conflict-box"><b>Конфликт источников: ${c3.attr}</b>
      <div class="conflict-opts"><div><b>1987</b>Wikidata · вес ${(SOURCES.wikidata.r * 0.9).toFixed(2)}</div><div><b>1991</b>Реестр · вес ${(SOURCES.registry.r * 0.85).toFixed(2)}</div></div>
      <span class="sub">Разница score меньше 1.0, поэтому система не выбирает значение сама. Год влияет на M5: в 1987–1991 менялись сейсмические нормы.</span>
      <div class="qa" style="margin-top:12px"><a class="pill dark" href="#verify">В очередь верификации</a><button class="pill dark" data-claim="c3">Посмотреть доказательства</button></div></div>` : ''}
    <div class="glass card"><h3>Утверждения прогона</h3>${claimsTable(C)}</div>`;
  }
  if (tab === 'structure') {
    body = `<div class="grid g-2">
      <div class="glass card"><h3>Схема плана типового этажа</h3>${planSVG(state.drawingsUploaded)}</div>
      <div class="glass card"><h3>Конструктивные утверждения</h3>${claimsTable(C.filter(c => ['c1', 'c2', 'c5', 'c6', 'c7'].includes(c.id)))}
        <p class="sub" style="margin-top:14px">M4 строит схему по типологии «каркасно-монолитный, 9 эт., конец 1980-х» и контуру OSM. До загрузки чертежа все элементы схемы — гипотезы с весом источника 0.35.</p>
        ${can('assert') ? `<button class="pill dark" style="margin-top:8px" id="assertBtn">+ Добавить своё утверждение</button>` : `<p class="sub">Добавлять утверждения могут архитектор и инженер.</p>`}
      </div></div>`;
  }
  if (tab === 'seismic') {
    const H = [6, 7, 8, 9, 10], V = ['A', 'B', 'C', 'D', 'E'], vi = { A: 4, B: 3, C: 2, D: 1, E: 0 };
    const tierOf = (h, v) => { const s = (h - 5) + vi[v]; return s <= 2 ? 0 : s <= 4 ? 1 : s <= 6 ? 2 : 3; };
    const vClass = state.drawingsUploaded ? 'C' : 'C';
    const t = tierOf(9, vClass);
    body = `<div class="grid g-main">
      <div class="glass card"><h3>Опасность × уязвимость</h3>
        <div class="matrix"><div class="h">Класс V \\ баллы</div>${H.map(h => `<div class="h">${h}</div>`).join('')}
          ${V.map(v => `<div class="h">${v}${v === 'A' ? ' (выс.)' : v === 'E' ? ' (низ.)' : ''}</div>${H.map(h => { const ti = tierOf(h, v); return `<div class="c ${h === 9 && v === vClass ? 'on' : ''}" style="background:${TIERS[ti][1]}${h === 9 && v === vClass ? '' : '55'}">${h === 9 && v === vClass ? '●' : ''}</div>`; }).join('')}`).join('')}
        </div>
        <p class="sub" style="margin-top:16px">Опасность: <b>9 баллов</b> по карте общего сейсмического районирования (факт, вес 0.9). Уязвимость: класс <b>C</b> по EMS-98 для ж/б каркаса без подтверждённых антисейсмических мер.</p>
      </div>
      <div class="dark-card"><span class="eyebrow" style="color:rgba(244,238,230,.55)">Класс скрининга</span>
        <h3 style="font-family:var(--display);font-size:42px;margin:12px 0 6px;color:${TIERS[t][1]}">${TIERS[t][0]}</h3>
        <p class="sub">Достоверность входа уязвимости: ${state.drawingsUploaded ? '0.81' : '0.58'}. ${state.drawingsUploaded ? '' : 'Ниже 0.6 — рекомендуется план 1 этажа.'}</p>
        <div style="margin-top:18px;padding:14px;border:1px dashed rgba(244,238,230,.35);border-radius:14px;font-size:12.5px;line-height:1.6;color:rgba(244,238,230,.8)">Предварительный аналитический скрининг. Не является заключением инженерного обследования или экспертизы. Статус: <b>screening</b>.</div>
      </div></div>
      <div class="glass card"><h3>Факторы уязвимости</h3>
        ${[
          ['+1', '#c47a45', 'Нерегулярность плана: Г-образная форма без шва', 'c5'],
          ['+1', '#c2a35a', 'Возможный гибкий первый этаж (витрины)', 'c7'],
          ['?', '#9b9187', 'Год постройки не определён: до или после изменения норм', 'c3'],
          ['0', '#7f9a76', 'Этажность в типологическом диапазоне (9 эт.)', 'c2'],
        ].map(f => `<div class="factor"><span class="sev" style="background:${f[1]}">${f[0]}</span><span>${f[2]}</span><button class="pill dark" style="height:34px;padding:0 14px" data-claim="${f[3]}">Источник</button></div>`).join('')}
        ${can('verify_struct') ? '<p class="sub" style="margin-top:12px">Как инженер вы можете подтвердить или отклонить фактор. После этого M5 пересчитается.</p>' : ''}
      </div>`;
  }
  if (tab === 'context') {
    const L = state.layers;
    const names = { buildings: 'Застройка', transport: 'Транспорт', social: 'Соцобъекты', green: 'Озеленение', seismic: 'Сейсмозона', radius: 'Радиус 500 м' };
    body = `<div class="grid g-main">
      <div class="map" id="map">${mapSVG()}</div>
      <div style="display:flex;flex-direction:column;gap:18px">
        <div class="glass card"><h3>Слои</h3><div class="layers">${Object.keys(names).map(k => `<div class="toggle ${L[k] ? 'on' : ''}" data-layer="${k}">${names[k]}<span class="sw"></span></div>`).join('')}</div></div>
        <div class="glass card"><h3>Квартал · M6</h3><div class="grid g-2" style="gap:14px">
          <div class="metric"><b>0.41</b><span>коэф. застройки</span></div><div class="metric"><b>7.2</b><span>сред. этажность</span></div>
          <div class="metric"><b>4</b><span>остановки ≤ 500 м</span></div><div class="metric"><b>3</b><span>школы, поликлиники</span></div>
        </div><p class="sub" style="margin-top:12px">Источник: снимок Overpass от 30.11.2026. Метрики считаются в PostGIS.</p></div>
      </div></div>`;
  }
  if (tab === 'evidence') {
    body = `<div class="glass card"><h3>Доказательная база</h3>
      <table class="claims"><thead><tr><th>Утверждение</th><th>Источник</th><th>Значение</th><th>r источника</th><th>p модуля</th><th>w = r·p</th></tr></thead><tbody>
      ${C.flatMap(c => explain(c).map((e, i) => `<tr class="clickable" data-claim="${c.id}"><td>${i ? '' : `<b>${c.attr}</b>`}</td><td><span class="chip src">${SOURCES[e.s].name}</span></td><td>${e.v}</td><td>${SOURCES[e.s].r.toFixed(2)}</td><td>${e.p.toFixed(2)}</td><td><b>${e.w.toFixed(2)}</b></td></tr>`)).join('')}
      </tbody></table></div>`;
  }
  if (tab === 'drawings') {
    body = `<div class="grid g-2">
      <div class="drop" id="drop">${state.drawingsUploaded ? `<h3>План 1 этажа загружен</h3><p class="sub">M7 извлёк 6 осей, 4 ряда, толщину стен ядра 200 мм. Создана версия v3.</p>` : `
        <span class="round-ic" style="margin:0 auto;background:var(--ink);color:var(--cream)">${ic.up}</span>
        <h3>Перетащите план, разрез или фасад</h3><p class="sub">PDF, PNG, JPG. Для демо нажмите, чтобы «загрузить» план 1 этажа.</p>`}</div>
      <div class="glass card"><h3>Что изменит чертёж</h3>
        ${[['Сетка осей', '0.35 → 0.88', 'гипотеза → факт'], ['Форма плана', '0.64 → 0.91', 'гипотеза → факт'], ['Гибкий первый этаж', '0.52 → 0.79', 'уточнение'], ['Класс уязвимости', 'вход 0.58 → 0.81', 'пересчёт M5']]
          .map(r => `<div class="match"><span>${r[0]}</span><span class="diff-up">${r[1]}</span><span class="chip">${r[2]}</span></div>`).join('')}
        ${!can('drawings') ? '<p class="sub" style="margin-top:12px">Загрузка чертежей доступна архитектору, инженеру и верификатору.</p>' : ''}
      </div></div>`;
  }
  if (tab === 'versions') {
    body = `<div class="grid g-2">
      <div class="glass card"><h3>История прогонов</h3>
        ${OBJ.runs.slice().reverse().map(r => `<div class="obj" style="grid-template-columns:54px 1fr auto"><div class="ring" style="--v:${Math.round(r.conf * 100)};width:48px;height:48px"><span style="width:38px;height:38px;font-size:11px">${r.conf.toFixed(2)}</span></div>
          <div><b>v${r.v} · ${r.note}</b><span>${r.date} · trigger: ${r.trigger}</span></div><button class="pill dark" data-run="${r.v}" style="height:34px;padding:0 14px">Открыть</button></div>`).join('')}
      </div>
      <div class="glass card"><h3>Diff v${Math.max(1, OBJ.runs.length - 1)} → v${OBJ.runs.length}</h3>
        ${(OBJ.runs.length >= 3
          ? [['Сетка осей', '0.35', '0.88', 'Чертёж (M7)'], ['Форма плана', '0.64', '0.91', 'Чертёж (M7)'], ['Гибкий 1 этаж', '0.52', '0.79', 'Чертёж (M7)']]
          : [['Этажность', '0.84', '0.96', 'Инженер'], ['Несущая система', '0.69', '0.82', 'Реестр'], ['Год постройки', '0.71', '0.48', 'Реестр → конфликт']])
          .map(d => `<div class="match"><span>${d[0]}</span><span>${d[1]} → <span class="${+d[2] > +d[1] ? 'diff-up' : 'diff-down'}">${d[2]}</span></span><span class="chip src">${d[3]}</span></div>`).join('')}
        <p class="sub" style="margin-top:12px">Прогоны неизменяемы. Ручные утверждения переносятся в новую версию как свидетельства.</p>
      </div></div>`;
  }
  return studioShell(tab, body);
};

views.compare = () => {
  const objs = [
    { n: OBJ.name, base: true, v: ['Монолитный каркас|0.82', '9|0.96', '1987 · 1991|0.48', 'Г-образный|0.64', '9 баллов|0.90', 'C|0.58', 'Повышенный|—'] },
    { n: 'Школа, Бостандыкский р-н', v: ['Кирпич, ж/б перекрытия|0.67', '3|0.92', '1964|0.81', 'П-образный|0.77', '9 баллов|0.90', 'B|0.61', 'Повышенный|—'] },
    { n: 'Административное здание', v: ['Сборный ж/б каркас|0.88', '12|0.97', '1972|0.93', 'Прямоугольный|0.95', '9 баллов|0.90', 'C|0.84', 'Повышенный|—'] },
  ];
  const attrs = ['Несущая система', 'Этажность', 'Год постройки', 'Форма плана', 'Опасность', 'Класс уязвимости', 'Класс скрининга'];
  return `
  <div class="view-title fade-in"><div><span class="eyebrow">Коллекция «Каркасные здания Алматы»</span><h1>Матрица <span class="script">аналогов</span></h1></div>
    <button class="btn" id="exportCmp">Экспорт таблицы <span class="btn-ic">${ic.arrow}</span></button></div>
  <div class="glass card fade-in" style="overflow:auto"><table class="cmp">
    <thead><tr><th>Признак</th>${objs.map(o => `<th>${o.n}${o.base ? ' · эталон' : ''}</th>`).join('')}</tr></thead>
    <tbody>${attrs.map((a, i) => `<tr><td>${a}</td>${objs.map((o, j) => {
      const [val, cf] = o.v[i].split('|'); const diff = j > 0 && val !== objs[0].v[i].split('|')[0];
      return `<td class="cell ${o.base ? 'base' : diff ? 'diffcell' : ''}"><b>${val}</b>${cf !== '—' ? confBar(+cf) : '<span class="chip src">screening</span>'}</td>`;
    }).join('')}</tr>`).join('')}</tbody></table>
    <p class="sub" style="margin-top:14px">Каждая ячейка — утверждение со своей достоверностью. Подсвечены расхождения с эталоном.</p></div>`;
};

const QUEUE = [
  { id: 'c3', title: 'Год постройки: 1987 или 1991', obj: OBJ.name, ev: 'Wikidata: 1987 (w 0.63) · Реестр: 1991 (w 0.68). Влияет на класс уязвимости M5.', struct: false },
  { id: 'c7', title: 'Гибкий первый этаж', obj: OBJ.name, ev: 'Vision: остеклённый первый этаж (w 0.33). Конструктивное утверждение — нужен инженер.', struct: true },
  { id: 'c5', title: 'Форма плана: Г-образная', obj: OBJ.name, ev: 'Vision (w 0.35) + контур OSM (w 0.48). Пользователь оспорил: «пристройка отделена швом».', struct: true },
];
views.verify = () => `
  <div class="view-title fade-in"><div><span class="eyebrow">Очередь верификации</span><h1>Спорные <span class="script">утверждения</span></h1></div></div>
  <div class="glass card fade-in">${QUEUE.map(q => {
    const allowed = q.struct ? can('verify_struct') : (can('verify') || can('verify_struct'));
    const res = state.resolved[q.id];
    return `<div class="queue-item"><div><h4>${q.title} ${chip(claim(q.id).status)}</h4><div class="ev">${q.obj}<br>${q.ev}</div></div>
      <div>${res ? `<span class="resolved">${res}</span>` : `<div class="qa">
        <button class="ok" data-res="${q.id}:verified" ${allowed ? '' : 'disabled'}>Подтвердить</button>
        <button data-res="${q.id}:rejected" ${allowed ? '' : 'disabled'}>Отклонить</button>
        <button data-res="${q.id}:request">Запросить данные</button></div>`}
      ${allowed ? '' : `<div class="sub" style="font-size:11.5px;margin-top:6px;text-align:right">Нужна роль ${q.struct ? 'инженера или верификатора' : 'верификатора'}</div>`}</div></div>`;
  }).join('')}</div>`;

views.projects = () => `
  <div class="view-title fade-in"><div><span class="eyebrow">Проекты / папки</span><h1>Работа и <span class="script">экспорт</span></h1></div>
    <button class="btn">Новая папка <span class="btn-ic">${ic.plus}</span></button></div>
  <div class="grid g-4 fade-in">${[['Предпроект: ул. Абая', '5 объектов · команда 3', 'team'], ['Курсовая: каркасы', '8 объектов · личная', 'personal'], ['Избранное', '14 объектов', 'fav'], ['Медеуский район', '38 объектов · урбанистика', 'team']]
    .map(f => `<div class="glass folder"><span class="ic">${ic.projects}</span><h4>${f[0]}</h4><span class="sub">${f[1]}</span></div>`).join('')}</div>
  <div class="glass card fade-in"><h3>Шаблоны отчётов</h3>
    ${[['PDF', 'Краткая сводка', '1 страница · карточка, факты, класс скрининга, QR на версию', true],
       ['PDF', 'Инженерно-аналитический отчёт', 'Все утверждения с источниками, конфликты, факторы уязвимости', can('export_eng')],
       ['XLSX', 'Сравнительная таблица аналогов', 'Матрица признаков с достоверностью', true],
       ['PDF', 'Учебный разбор', 'Гипотезы студента против системы, рубрика', can('learn')],
       ['GEO', 'Датасет GeoJSON / CSV', 'Объекты и атрибуты с confidence', can('dataset')]]
      .map(r => `<div class="report"><span class="ic">${r[0]}</span><div><b>${r[1]}</b><span>${r[2]}</span></div>
        <button class="pill dark" style="height:36px" data-report="${r[1]}" ${r[3] ? '' : 'disabled title="Недоступно для вашей роли"'}>${r[3] ? 'Сформировать' : 'Нет доступа'}</button></div>`).join('')}
  </div>`;

views.learn = () => {
  const qs = [['Несущая система', ['Кирпичные стены', 'Монолитный ж/б каркас', 'Сборный ж/б каркас', 'Деревянный каркас'], 'Монолитный ж/б каркас'],
              ['Форма плана', ['Прямоугольная', 'Г-образная', 'П-образная'], 'Г-образная'],
              ['Класс уязвимости EMS-98', ['A', 'B', 'C', 'D'], 'C']];
  return `
  <div class="view-title fade-in"><div><span class="eyebrow">Учебное пространство · задание 2</span><h1>Сначала <span class="script">гипотеза</span></h1></div></div>
  <div class="grid g-2 fade-in">
    <div class="photo">${buildingSVG()}<span class="chip badge" style="background:rgba(255,255,255,.85)">Объект задания</span></div>
    <div class="glass card"><h3>Ваши гипотезы</h3><p class="sub">Ответ системы скрыт, пока вы не отправите свои гипотезы.</p>
      <div class="hyp-form">${qs.map((q, i) => `<label>${q[0]}<select data-q="${i}"><option value="">— выберите —</option>${q[1].map(o => `<option>${o}</option>`).join('')}</select></label>`).join('')}</div>
      <button class="btn" style="margin-top:18px" id="reveal">Раскрыть ответ системы <span class="btn-ic">${ic.arrow}</span></button>
      <div id="learnResult" style="margin-top:16px"></div>
    </div></div>`;
};
views.learn.qs = [['Несущая система', 'Монолитный ж/б каркас', 0.82], ['Форма плана', 'Г-образная', 0.64], ['Класс уязвимости EMS-98', 'C', 0.58]];

// ---------------- Drawer: доказательства по утверждению ----------------
function openClaim(id) {
  const c = claim(id); const ex = explain(c);
  const struct = ['c1', 'c5', 'c6', 'c7'].includes(id);
  const allowed = struct ? can('verify_struct') : (can('verify') || can('verify_struct'));
  $('#drawer').innerHTML = `<button class="close" id="closeDr">✕</button>
    <span class="eyebrow">${c.module} · утверждение</span><h3>${c.attr}</h3>
    <div style="display:flex;gap:10px;align-items:center;margin-bottom:18px"><b style="font-size:18px">${c.val}</b>${chip(c.status)}</div>
    ${confBar(c.conf)}
    <div class="eyebrow" style="margin:22px 0 10px">Свидетельства</div>
    ${ex.map(e => `<div class="ev-item"><b>${SOURCES[e.s].name}</b> → ${e.v}<div class="w"><span>r ${SOURCES[e.s].r.toFixed(2)} × p ${e.p.toFixed(2)}</span><span>w = <b>${e.w.toFixed(2)}</b> · logit ${e.l.toFixed(2)}</span></div></div>`).join('')}
    <p class="sub" style="font-size:12.5px;line-height:1.6">${c.status === 'conflict' ? 'Два источника с w ≥ 0.5 дают разные значения, Δscore < 1.0 — статус «конфликт».' : c.status === 'hypothesis' ? 'Нет источника с r ≥ 0.8 — значение остаётся гипотезой.' : 'Есть источник с r ≥ 0.8 и нет конфликта.'}</p>
    <div class="qa" style="margin-top:16px;flex-wrap:wrap">
      <button class="ok" data-res="${id}:verified" ${allowed ? '' : 'disabled'}>Подтвердить</button>
      <button data-res="${id}:rejected" ${allowed ? '' : 'disabled'}>Отклонить</button>
      <button data-res="${id}:request">Оспорить</button></div>
    ${allowed ? '' : `<p class="sub" style="font-size:12px">Подтверждать ${struct ? 'конструктивные утверждения может инженер или верификатор' : 'может верификатор'}.</p>`}`;
  $('#drawer').classList.add('open');
}

// ---------------- Роутер и события ----------------
const NAV = [['hub', 'Hub'], ['studio', 'Студия объекта'], ['compare', 'Матрица аналогов'], ['verify', 'Верификация'], ['projects', 'Проекты и экспорт'], ['learn', 'Учебное пространство']];
function render() {
  let [path, query] = location.hash.slice(1).split('?');
  if (query) { const r = new URLSearchParams(query).get('role'); if (ROLES[r]) { state.role = r; localStorage.setItem('strata-role', r); } history.replaceState(null, '', '#' + path); }
  let [view, tab] = (path || 'hub').split('/');
  if (!views[view]) view = 'hub';
  $('#rail').innerHTML = `<a class="logo" href="index.html" title="На главную"><span class="logo-grid"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i></span></a>
    ${NAV.map(([id, n], i) => `${i === 2 ? '<span class="rail-sep"></span>' : ''}<a class="rail-btn ${id === view ? 'is-active' : ''}" href="#${id}${id === 'studio' ? '/overview' : ''}">${ic[id]}<span class="lbl">${n}</span></a>`).join('')}`;
  $('#roleSwitch').innerHTML = Object.entries(ROLES).map(([id, r]) => `<button data-role="${id}" class="${id === state.role ? 'is-active' : ''}">${r.name}</button>`).join('');
  const navName = NAV.find(n => n[0] === view)[1];
  $('#crumbs').innerHTML = `STRATA / <b>${navName}</b>${view === 'studio' ? ' / ' + TABS.find(t => t[0] === (tab || 'overview'))[1] : ''}`;
  $('#view').innerHTML = `<div style="display:flex;flex-direction:column;gap:18px">${views[view](tab)}</div>`;
}

function setClaim(id, status) {
  const c = claim(id);
  if (status === 'verified') { c.status = 'verified'; c.conf = Math.max(c.conf, 0.95); if (id === 'c3') c.val = '1991'; }
  if (status === 'rejected') { c.status = 'rejected'; c.conf = 0.1; }
}

function uploadDrawing() {
  if (state.drawingsUploaded) return;
  if (!can('drawings')) { toast('Загрузка чертежей недоступна для роли «' + ROLES[state.role].name + '»'); return; }
  const drop = $('#drop'); if (drop) drop.innerHTML = '<h3>M7 разбирает чертёж…</h3><p class="sub">OCR · векторизация · сопоставление с контуром OSM</p>';
  setTimeout(() => {
    state.drawingsUploaded = true;
    Object.assign(claim('c6'), { conf: 0.88, status: 'fact', val: '6 × 6 м (чертёж)' }); claim('c6').ev.push(['drawing', '6×6', 1]);
    Object.assign(claim('c5'), { conf: 0.91, status: 'fact' }); claim('c5').ev.push(['drawing', 'Г-образный', 1]);
    Object.assign(claim('c7'), { conf: 0.79, val: 'Да: колонны 1 этажа без заполнения' }); claim('c7').ev.push(['drawing', 'открытый каркас', 0.9]);
    OBJ.runs.push({ v: 3, trigger: 'drawing_added', date: '03.12.2026 ' + new Date().toTimeString().slice(0, 5), conf: 0.83, note: 'Загружен план 1 этажа' });
    state.run = 3;
    toast('Создана версия v3 · достоверность 0.74 → 0.83');
    render();
  }, 1400);
}

document.addEventListener('click', e => {
  const t = e.target;
  const role = t.closest('[data-role]'); if (role) { state.role = role.dataset.role; localStorage.setItem('strata-role', state.role); render(); toast('Роль: ' + ROLES[state.role].name); return; }
  const res = t.closest('[data-res]');
  if (res) {
    if (res.disabled) return;
    const [id, st] = res.dataset.res.split(':');
    if (st === 'request') { state.resolved[id] = 'Запрос отправлен'; toast('Запрос данных отправлен владельцу объекта'); }
    else { setClaim(id, st); state.resolved[id] = st === 'verified' ? '✓ Подтверждено · пересчёт M5' : '✕ Отклонено · пересчёт M5'; toast('Решение записано в журнал, зависимые модули пересчитаны'); }
    $('#drawer').classList.remove('open'); render(); return;
  }
  const cl = t.closest('[data-claim]'); if (cl) { openClaim(cl.dataset.claim); return; }
  if (t.closest('#closeDr')) { $('#drawer').classList.remove('open'); return; }
  const lay = t.closest('[data-layer]'); if (lay) { const k = lay.dataset.layer; state.layers[k] = !state.layers[k]; lay.classList.toggle('on'); $('#map').innerHTML = mapSVG(); return; }
  if (t.closest('#drop')) { uploadDrawing(); return; }
  const run = t.closest('[data-run]'); if (run) { state.run = +run.dataset.run; location.hash = '#studio/overview'; render(); return; }
  const rep = t.closest('[data-report]'); if (rep && !rep.disabled) { toast(`«${rep.dataset.report}»: в прототипе формирование PDF имитируется`); return; }
  if (t.closest('#exportCmp')) { toast('Экспорт XLSX: в прототипе имитируется'); return; }
  if (t.closest('#assertBtn')) { toast('Утверждение сохранится со статусом user_asserted (вес 0.6)'); return; }
  if (t.closest('#reveal')) {
    const picks = [...document.querySelectorAll('[data-q]')].map(s => s.value);
    if (picks.some(p => !p)) { toast('Сначала заполните все гипотезы'); return; }
    const qs = views.learn.qs; const ok = picks.filter((p, i) => p === qs[i][1]).length;
    $('#learnResult').innerHTML = qs.map((q, i) => `<div class="match"><span>${q[0]}: <b>${picks[i]}</b></span><span class="${picks[i] === q[1] ? 'diff-up' : 'diff-down'}">${picks[i] === q[1] ? '✓ совпало' : '✕ система: ' + q[1]}</span><span class="chip src">conf ${q[2]}</span></div>`).join('')
      + `<p class="sub" style="margin-top:12px">Совпадение: <b>${ok} из ${qs.length}</b>. Работа уходит преподавателю с комментариями по каждому утверждению.</p>`;
  }
});
document.addEventListener('change', e => { if (e.target.id === 'verSel') { state.run = +e.target.value; render(); } });
document.addEventListener('dragover', e => { const d = e.target.closest?.('#drop'); if (d) { e.preventDefault(); d.classList.add('over'); } });
document.addEventListener('drop', e => { const d = e.target.closest?.('#drop'); if (d) { e.preventDefault(); uploadDrawing(); } });
document.addEventListener('keydown', e => { if (e.key === 'Escape') $('#drawer').classList.remove('open'); });
addEventListener('hashchange', render);
render();
