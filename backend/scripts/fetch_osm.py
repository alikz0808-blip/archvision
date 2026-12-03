"""Обновляет генпланы объектов каталога в базе из основного API OpenStreetMap.

Запуск: backend\.venv\Scripts\python.exe backend\scripts\fetch_osm.py [slug ...]
То же делает кнопка «Обновить генплан» в админке.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app  # noqa: E402,F401
from sqlalchemy import select  # noqa: E402

from app.catalog_models import CatalogObject, SitePlan  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.osm_site import fetch  # noqa: E402
from app.seed import init_db  # noqa: E402

with SessionLocal() as db:
    init_db(db)
    for o in db.scalars(select(CatalogObject).order_by(CatalogObject.id)):
        if sys.argv[1:] and o.slug not in sys.argv[1:]:
            continue
        try:
            data = fetch(o.lat, o.lon)
        except Exception as e:  # noqa: BLE001
            print(f"{o.slug}: ошибка {e}")
            continue
        sp = db.get(SitePlan, o.id) or SitePlan(object_id=o.id)
        sp.data, sp.retrieved, sp.features = data, data["retrieved"], len(data["features"])
        db.merge(sp)
        db.commit()
        print(f"{o.slug}: {len(data['features'])} объектов")
        time.sleep(1.5)