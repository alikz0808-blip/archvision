r"""Заранее скачать все фото каталога в базу (таблица photo_cache), чтобы сайт не зависел от лимитов Wikimedia.

Запуск: backend\.venv\Scripts\python.exe backend\scripts\cache_photos.py
Качает медленно и с паузами; при повторном запуске пропускает уже скачанное.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app import photo_cache  # noqa: E402
from app.catalog_models import CatalogPhoto  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.seed import init_db  # noqa: E402

# ширины, которые запрашивает сайт: карточки — 500, страница объекта и главная — 1280
JOBS = {"photo": (500, 1280), "plan": (1280,)}

with SessionLocal() as db:
    init_db(db)
    photos = db.scalars(select(CatalogPhoto)).all()
    todo = [(p.url, w) for p in photos for w in JOBS.get(p.kind, (500,)) if photo_cache.parse(p.url)]
    ok = fail = 0
    for i, (url, w) in enumerate(todo, 1):
        try:
            got = photo_cache.get(db, url, w, fetch=False)
            if got is None:
                photo_cache.get(db, url, w)
                time.sleep(1.5)
            ok += 1
        except photo_cache.PhotoError as e:
            fail += 1
            print(f"  ! {url.rsplit('/', 1)[-1]} @{w}: {e}", flush=True)
            time.sleep(20 if e.status == 429 else 2)
        if i % 20 == 0:
            print(f"{i}/{len(todo)}: готово {ok}, ошибок {fail}", flush=True)
    # уже сохранённые слишком тяжёлые копии (оригиналы вместо превью) — уменьшить на месте
    from app.catalog_models import PhotoCache  # noqa: E402
    for row in db.scalars(select(PhotoCache).where(PhotoCache.size > 700_000)):
        w = int(row.key.split("/", 1)[0])
        data, ctype = photo_cache.shrink(row.data, row.content_type, w)
        if len(data) < row.size:
            print(f"  уменьшено {row.key}: {row.size // 1024} → {len(data) // 1024} КБ", flush=True)
            row.data, row.content_type, row.size = data, ctype, len(data)
            db.commit()
    print(f"Итого: {ok} из {len(todo)} в кеше, ошибок {fail}; {photo_cache.stats(db)}", flush=True)
