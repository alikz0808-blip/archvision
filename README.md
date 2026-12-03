# ArchVision AI — GASA Vision

Платформа многослойного анализа зданий: фото → утверждения с источниками и достоверностью →
предварительный сейсмический скрининг. Архитектура и план — в [docs/architecture.md](docs/architecture.md).

| Папка | Что внутри |
|---|---|
| `index.html`, `app.html`, `assets/` | Ранний дизайн-прототип (STRATA, без backend) — устарел |
| `backend/` | FastAPI, SQLAlchemy, конвейер M0–M5, слияние достоверности, PDF |
| `backend/app/showcase/` | Каталог примеров: `objects.json` (Wikidata, Википедия, Commons, редакционная справка) и `osm/*.json` (генпланы) |
| `frontend/` | React + TypeScript + Vite |
| `docs/` | Системная архитектура и продуктовая концепция |

## Запуск

Нужны Python 3.13 (с python.org) и Node.js. Первый раз:

```powershell
cd backend
uv venv .venv --python 3.13 --python-preference only-system
uv pip install --python .venv\Scripts\python.exe fastapi "uvicorn[standard]" sqlalchemy pydantic-settings python-multipart pillow httpx fpdf2 pytest anthropic pyjwt
cd ..\frontend
npm.cmd install
```

Дальше — двойной клик по `start.cmd` (или `.\start.cmd` в PowerShell) и откройте http://127.0.0.1:8000.

Для разработки фронтенда с горячей перезагрузкой: API отдельно (`backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload`),
фронтенд — `npm.cmd run dev` в `frontend` (http://localhost:5174, запросы `/api` проксируются на :8000).

Тесты: `backend\.venv\Scripts\python.exe -m pytest backend\tests -q`

Настройки — в `backend/.env` (образец: [backend/.env.example](backend/.env.example)).

### Демо-аккаунт (только локальная база)

`demo-architect@strata.test` / `strata-demo-2026`, роль «Архитектор».

## Каталог примеров

8 всемирно известных объектов: Саграда Фамилия, Вознесенский собор (Алматы), Сиднейский оперный театр,
Музей Гуггенхайма в Бильбао, Дом над водопадом, Бурдж-Халифа, Байтерек, Айя-София.
Страница объекта: паспорт, генплан (OSM, ~250 м), план с Commons или схема пятна застройки, утверждения с доказательствами,
сейсмический скрининг, источники и лицензии. Доступно без входа: `/examples`.

- Фото подгружаются с Wikimedia Commons (не копируются в проект); автор и лицензия подписаны под каждым снимком.
- Обновить генпланы: `backend\.venv\Scripts\python.exe backend\scripts\fetch_osm.py [slug ...]`.
- Сведения Wikidata — снимок на 03.12.2026; поле `curated` в `objects.json` — редакционная справка, в интерфейсе подписана отдельно (вес 0.7).

## Что реализовано в MVP

- Роли «Студент» и «Архитектор»; вход по email и паролю (PBKDF2, JWT).
- Загрузка фото, EXIF GPS или ручные координаты, режимы «экспресс» и «глубокий».
- Модули: **M0** EXIF, **M1** Claude Vision (структурированный ответ; без `ANTHROPIC_API_KEY` пропускается),
  **M2** Nominatim + Overpass, **M3** Wikidata SPARQL, **M5** сейсмический скрининг (EMS-98 × баллы + факторы).
- Слияние свидетельств по формуле из раздела 3.3: статусы факт / гипотеза / конфликт / проверено, альтернативы.
- Неизменяемые версии прогонов, кеш модулей по хэшу входа, ручные утверждения архитектора → новая версия, diff версий.
- Студия объекта: сводка, доказательства (r · p = w), сейсмика, версии; избранное; PDF «Краткая сводка».

## Честные ограничения

- **Сейсмичность — демо-таблица** (агломерация Алматы, 9 баллов, надёжность 0.5), а не официальная карта ОСР.
  Вне этих точек M5 пишет «опасность не определена». Для реальной работы таблицу `seismic_zones` нужно заполнить по действующему СП РК.
- База: SQLite локально или PostgreSQL (Neon и др.) через `ARCHVISION_DATABASE_URL`; фото хранятся в самой БД. PostGIS пока не используется,
  участок (site) объединён со зданием. Новые колонки докатываются при запуске (`db.upgrade_schema`), Alembic — в v1.5.
- Конвейер выполняется в фоновом потоке процесса, а не в очереди Celery (это v1.5).
- Wikidata и Overpass ограничивают запросы без контакта в User-Agent — задайте `ARCHVISION_HTTP_USER_AGENT`.
- Smart App Control в Windows блокирует C-расширения SQLAlchemy; приложение само включает режим на чистом Python.
