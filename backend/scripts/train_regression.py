r"""Обучить регрессию «этажность» на зданиях Алматы из OSM, у которых этажность указана.

Запуск: backend\.venv\Scripts\python.exe backend\scripts\train_regression.py
Участки OSM берутся из backend/data/atlas_raw (их скачивает build_atlas.py).
Результат — backend/app/showcase/regression_floors.json.gz (обучающие точки kNN и метрики).
"""
import glob
import gzip
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
from app import ml_regression as reg  # noqa: E402
from app.atlas import RAW_DIR, _num  # noqa: E402
from app.catalog_service import _area, _to_xy  # noqa: E402


def osm_rows() -> list[dict]:
    seen, rows = set(), []
    for f in sorted(glob.glob(str(RAW_DIR / "*.json"))):
        for el in json.load(open(f, encoding="utf8")):
            if el["id"] in seen:
                continue
            seen.add(el["id"])
            t = el.get("tags", {})
            lv = _num(t.get("building:levels"))
            if not lv or not 0 < lv <= 60:
                continue
            g = [(p["lat"], p["lon"]) for p in el["geometry"]]
            lat, lon = sum(p[0] for p in g) / len(g), sum(p[1] for p in g) / len(g)
            xy = _to_xy(g, lat, lon)
            if len(xy) > 1 and xy[0] == xy[-1]:
                xy = xy[:-1]
            if len(xy) < 3:
                continue
            a = _area(xy)
            if a < 12:
                continue
            per = sum(math.dist(xy[i], xy[i - 1]) for i in range(len(xy)))
            rows.append({"lat": lat, "lon": lon, "area": a, "compactness": min(1.0, 4 * math.pi * a / per ** 2),
                         "vertices": len(xy), "building": t.get("building"), "levels": round(lv)})
    return rows


rows = osm_rows()
print(f"OSM: зданий с этажностью {len(rows)}")
floors = reg.train_floors(rows)
for a, m in floors["metrics"].items():
    print(f"  этажность {a:8s} MAE {m['mae']:5.2f}  R² {m['r2']:6.3f}  ±1 этаж {m['within']:.0%}")

with gzip.open(reg.FILE, "wt", encoding="utf-8") as fh:
    json.dump(floors, fh, ensure_ascii=False, separators=(",", ":"))
print(f"сохранено: {reg.FILE.name}, {reg.FILE.stat().st_size // 1024} КБ")
