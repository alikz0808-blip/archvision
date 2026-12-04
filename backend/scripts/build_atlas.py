r"""Собрать сейсмический атлас Алматы (≈20–40 минут при первом запуске, дальше участки берутся с диска).

Запуск: backend\.venv\Scripts\python.exe backend\scripts\build_atlas.py
Нужна обученная модель в базе (она обучается автоматически при первом запуске сайта).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app  # noqa: E402,F401
from app import atlas, catalog_models  # noqa: E402,F401
from app.db import SessionLocal  # noqa: E402
from app.ml_service import active_params  # noqa: E402
from app.seed import init_db  # noqa: E402

with SessionLocal() as db:
    init_db(db)
    ap = active_params(db)
if not ap:
    sys.exit("Нет обученной модели: запустите сайт или обучите модель на странице ИИ")
atlas.build(ap[1], log=lambda m: print(m, flush=True))
