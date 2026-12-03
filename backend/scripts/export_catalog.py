"""Выгрузить каталог из базы в backend/app/showcase (objects.json + osm/*.json).

Эти файлы — начальные данные: из них заполняется пустая база при первом запуске (например, на Render).
Запуск: backend\\.venv\\Scripts\\python.exe backend\\scripts\\export_catalog.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app  # noqa: E402,F401
from app import catalog_models  # noqa: E402,F401
from app.catalog_service import export_catalog  # noqa: E402
from app.db import SessionLocal  # noqa: E402

with SessionLocal() as db:
    rows = export_catalog(db, write_files=True)
    print(f"Выгружено объектов: {len(rows)}")
