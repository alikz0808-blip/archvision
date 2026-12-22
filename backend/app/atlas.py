"""Сейсмический атлас Алматы: массовая предварительная оценка всех зданий города по OpenStreetMap.

Сборка (scripts/build_atlas.py) скачивает контуры и теги зданий участками через Overpass, для каждого здания
считает признаки, прогноз несущей системы своей моделью и балл скрининга, привязывает к району и сохраняет
компактный файл app/showcase/atlas_almaty.json.gz. Сервер держит его в памяти и отдаёт агрегаты:
районы, сетку для тепловой карты и здания в видимой области карты.
"""
from __future__ import annotations

import gzip
import json
import math
import time
from functools import lru_cache
from pathlib import Path

import httpx
import numpy as np

from . import ml, ml_regression
from .catalog_service import _area, _shape_hint, _to_xy
from .config import settings
from .pipeline.m2_geo import OSM_BUILDING_TYPES
from .pipeline.m5_seismic import class_of_v, macroseismic, mixture

FILE = Path(__file__).resolve().parent / "showcase" / "atlas_almaty.json.gz"
RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "atlas_raw"
OVERPASS = ["https://maps.mail.ru/osm/tools/overpass/api/interpreter", "https://overpass-api.de/api/interpreter"]
BBOX = (43.12, 76.74, 43.41, 77.17)  # юг, запад, север, восток
TILE = (0.04, 0.05)
DISTRICTS = ["Алатауский район", "Алмалинский район", "Ауэзовский район", "Бостандыкский район", "Жетысуский район",
             "Медеуский район", "Наурызбайский район", "Турксибский район"]
GROUP_CODES = list(ml.GROUPS)  # masonry, concrete, steel, timber
TIERS = ["low", "moderate", "elevated", "high"]
RESIDENTIAL = {"apartments", "residential", "dormitory"}
HOUSE = {"house", "detached", "semidetached_house", "terrace", "bungalow"}
M2_PER_PERSON = 25.0      # жилая площадь на человека — грубое допущение для оценки
LIVING_SHARE = 0.75       # доля жилой площади в площади этажа
PERSONS_PER_HOUSE = 3.5
# В OSM у большинства зданий тип не указан (building=yes). Если на них нет признаков нежилого назначения, считаем:
# 60–300 м² — частный дом; крупные здания от 4 этажей — многоквартирный дом; остальные (сараи, склады) — без жителей.
NON_RESIDENTIAL_TAGS = ("amenity", "shop", "office", "tourism", "leisure", "healthcare", "industrial", "man_made", "craft",
                        "religion", "railway", "power", "military", "historic")
HOUSE_AREA = (60.0, 300.0)
FLATS_MIN_LEVELS = 4
FLATS_MIN_AREA = {"osm": 150.0, "model": 300.0}  # этажность от модели менее надёжна — порог площади выше
# Официальная численность: оценка по зданиям даёт близкий итог, остаток выравнивается общим множителем.
POPULATION_OFFICIAL = 2_390_000
POPULATION_SOURCE = "Бюро национальной статистики по г. Алматы: более 2,39 млн человек на 1 октября 2026 г."


def residents_of(tags: dict, area: float, levels: float | None, levels_from_model: bool) -> float:
    """Грубая оценка числа жителей здания по типу, площади и этажности."""
    b = tags.get("building", "")
    flats = area * (levels or 1) * LIVING_SHARE / M2_PER_PERSON
    if b in RESIDENTIAL:
        return flats
    if b in HOUSE:
        return PERSONS_PER_HOUSE
    if b != "yes" or any(k in tags for k in NON_RESIDENTIAL_TAGS):
        return 0.0
    if (levels or 1) >= FLATS_MIN_LEVELS and area >= FLATS_MIN_AREA["model" if levels_from_model else "osm"]:
        return flats
    return PERSONS_PER_HOUSE if HOUSE_AREA[0] <= area <= HOUSE_AREA[1] else 0.0


# ---------------- загрузка ----------------
def _overpass(query: str) -> dict:
    last = None
    for attempt in range(4):
        for ep in OVERPASS:
            try:
                r = httpx.post(ep, data={"data": query}, headers={"User-Agent": settings.http_user_agent}, timeout=240)
                if r.status_code == 200 and r.content[:1] == b"{":
                    return r.json()
                last = f"{ep}: HTTP {r.status_code}"
            except httpx.HTTPError as e:
                last = f"{ep}: {e.__class__.__name__}"
        time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"Overpass недоступен: {last}")


def _rings(parts: list[list]) -> list[list]:
    parts = [p[:] for p in parts if len(p) >= 2]
    out = []
    while parts:
        ring = parts.pop(0)
        changed = True
        while ring[0] != ring[-1] and changed:
            changed = False
            for i, p in enumerate(parts):
                if p[0] == ring[-1]:
                    ring += p[1:]
                elif p[-1] == ring[-1]:
                    ring += p[::-1][1:]
                elif p[-1] == ring[0]:
                    ring = p[:-1] + ring
                elif p[0] == ring[0]:
                    ring = p[::-1][:-1] + ring
                else:
                    continue
                parts.pop(i)
                changed = True
                break
        out.append(ring)
    return out


def fetch_districts() -> dict[str, list[list[tuple[float, float]]]]:
    q = ('[out:json][timeout:180];rel["boundary"="administrative"]["admin_level"="6"]'
         f'({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});out geom;')
    out = {}
    for e in _overpass(q)["elements"]:
        name = e["tags"].get("name:ru")
        if name not in DISTRICTS:
            continue
        parts = [[(p["lat"], p["lon"]) for p in m["geometry"]] for m in e["members"]
                 if m["type"] == "way" and m.get("role") != "inner" and m.get("geometry")]
        out[name] = [r for r in _rings(parts) if len(r) > 3]
    return out


def fetch_tiles(log=print) -> list[dict]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    s, w, n, e = BBOX
    lats = np.arange(s, n, TILE[0])
    lons = np.arange(w, e, TILE[1])
    total = len(lats) * len(lons)
    k = 0
    for la in lats:
        for lo in lons:
            k += 1
            f = RAW_DIR / f"tile_{la:.2f}_{lo:.2f}.json"
            if f.exists():
                continue
            q = f'[out:json][timeout:200];way["building"]({la:.4f},{lo:.4f},{la + TILE[0]:.4f},{lo + TILE[1]:.4f});out tags geom;'
            data = _overpass(q)
            f.write_text(json.dumps(data["elements"], separators=(",", ":")), encoding="utf-8")
            log(f"участок {k}/{total}: {len(data['elements'])} зданий")
            time.sleep(2)
    seen, items = set(), []
    for f in sorted(RAW_DIR.glob("tile_*.json")):
        for el in json.loads(f.read_text(encoding="utf-8")):
            if el["id"] not in seen and el.get("geometry"):
                seen.add(el["id"])
                items.append(el)
    return items


# ---------------- оценка одного здания (облегчённая, без запросов в сеть) ----------------
def _num(v):
    try:
        return float(str(v).replace(",", ".").split()[0]) if v not in (None, "") else None
    except ValueError:
        return None


def _point_in(polys, lat, lon) -> bool:
    for ring in polys:
        inside = False
        for (y1, x1), (y2, x2) in zip(ring, ring[1:] + ring[:1]):
            if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1 + 1e-15) + x1:
                inside = not inside
        if inside:
            return True
    return False


def build(params: dict, hazard_intensity: int = 9, log=print) -> dict:
    districts = fetch_districts()
    log(f"районов: {len(districts)}")
    dbbox = {d: (min(p[0] for r in rs for p in r), min(p[1] for r in rs for p in r),
                 max(p[0] for r in rs for p in r), max(p[1] for r in rs for p in r)) for d, rs in districts.items()}
    els = fetch_tiles(log)
    log(f"зданий скачано: {len(els)}")

    # соседи: в OSM примыкающие здания делят вершины
    node_owner: dict[tuple, list[int]] = {}
    for i, el in enumerate(els):
        for p in el["geometry"]:
            node_owner.setdefault((round(p["lat"], 7), round(p["lon"], 7)), []).append(i)
    def sane(v, hi):  # в OSM встречаются отрицательные и абсурдные значения
        return v if v and 0 < v <= hi else None
    levels_of = [sane(_num(el.get("tags", {}).get("building:levels")), 60) for el in els]

    # ИИ-регрессия: этажность для зданий, у которых в OSM нет ни этажности, ни высоты
    need = []
    for i, el in enumerate(els):
        if levels_of[i] or sane(_num(el.get("tags", {}).get("height")), 300):
            continue
        geom = [(p["lat"], p["lon"]) for p in el["geometry"]]
        la, lo = sum(p[0] for p in geom) / len(geom), sum(p[1] for p in geom) / len(geom)
        xy = _to_xy(geom, la, lo)
        need.append((i, (la, lo, _area(xy[:-1] if len(xy) > 1 and xy[0] == xy[-1] else xy), el.get("tags", {}).get("building"))))
    t0 = time.perf_counter()
    est = ml_regression.predict_floors_many([it for _, it in need]) or []
    floors_ai = {i: max(1.0, round(v)) for (i, _), v in zip(need, est)}
    log(f"этажность оценена моделью для {len(floors_ai)} зданий за {time.perf_counter() - t0:.0f} с")

    cols = {k: [] for k in ("lat", "lon", "lv", "lf", "yr", "ar", "g", "gp", "vc", "t", "ix", "d", "res", "pd")}
    d_names = list(districts)
    t0 = time.perf_counter()
    for i, el in enumerate(els):
        geom = [(p["lat"], p["lon"]) for p in el["geometry"]]
        lat = sum(p[0] for p in geom) / len(geom)
        lon = sum(p[1] for p in geom) / len(geom)
        district = next((j for j, d in enumerate(d_names)
                         if dbbox[d][0] <= lat <= dbbox[d][2] and dbbox[d][1] <= lon <= dbbox[d][3] and _point_in(districts[d], lat, lon)), -1)
        if district < 0:
            continue  # за пределами городской черты
        xy = _to_xy(geom, lat, lon)
        if len(xy) > 1 and xy[0] == xy[-1]:
            xy = xy[:-1]
        if len(xy) < 3:
            continue
        area = _area(xy)
        if area < 12:
            continue
        tags = el.get("tags", {})
        lv = levels_of[i]
        h = sane(_num(tags.get("height")), 300) or (lv * 3.2 if lv else None)
        lf = floors_ai.get(i)  # оценка модели (в featurize и индекс идёт как этажность)
        if lf:
            lv = lf
        yr = None
        sd = tags.get("start_date", "")
        if sd[:4].isdigit():
            yr = int(sd[:4])
        mats = {"brick": ["кирпич"], "concrete": ["бетон"], "reinforced_concrete": ["железобетон"], "panel": ["железобетон"],
                "wood": ["древесина"], "stone": ["камень"], "steel": ["сталь"], "metal": ["сталь"]}.get(tags.get("building:material", ""), [])
        btype = OSM_BUILDING_TYPES.get(tags.get("building", ""))
        feats = ml.featurize(year=yr, height_m=h, floors=lv, area_m2=area, materials=mats, building_type=btype, lat=lat)
        x = ml.standardize(ml.vec(feats), params["mean"], params["std"])
        probs, _ = ml.domain_adjust(ml.predict_logreg(params, x), params["classes"], feats)  # «дерево» — только по данным
        gi = int(np.argmax(probs))
        group = params["classes"][gi]
        system = ml.GROUP_TO_SYSTEM[group]
        shape, _ = _shape_hint(xy) if len(xy) <= 400 else ("irregular", 0)
        # соударение: делит вершины с соседом, у которого этажность отличается на 2 и более
        neigh = {j for p in el["geometry"] for j in node_owner[(round(p["lat"], 7), round(p["lon"], 7))] if j != i}
        pound = any(levels_of[j] and levels_of[i] and abs(levels_of[j] - levels_of[i]) >= 2 for j in neigh)  # только по данным OSM
        ms = macroseismic(system, hazard_intensity, yr, lv or (h / 3.2 if h else None),
                          irregular=shape != "rectangular" and area > 150, pounding=pound)
        vclass, tier, index = ms["vulnerability_class"], ms["tier"], ms["index"]
        if not mats:  # материал не указан в OSM — ожидаемый ущерб по вероятностям модели, а не по одной догадке
            mix = mixture({ml.GROUP_TO_SYSTEM[c]: float(p) for c, p in zip(params["classes"], probs)}, hazard_intensity, yr,
                          lv or (h / 3.2 if h else None), irregular=shape != "rectangular" and area > 150, pounding=pound)
            tier, index, vclass = mix["tier"], mix["index"], class_of_v(mix["v"])
        res = residents_of(tags, area, lv, bool(lf))
        for k, v in (("lat", round(lat, 6)), ("lon", round(lon, 6)), ("lv", int(lv) if lv else 0), ("lf", int(bool(lf))), ("yr", yr or 0), ("ar", round(area)),
                     ("g", gi), ("gp", round(float(probs[gi]) * 100)), ("vc", "ABCDEF".index(vclass)), ("t", TIERS.index(tier)),
                     ("ix", index), ("d", district), ("res", round(res, 1)), ("pd", int(pound))):
            cols[k].append(v)
        if i % 20000 == 0:
            log(f"оценено {i}/{len(els)} за {time.perf_counter() - t0:.0f} с")
    meta = {"city": "Алматы", "built": time.strftime("%Y-%m-%d"), "hazard_intensity": hazard_intensity,
            "districts": d_names, "groups": [params["classes"][i] for i in range(len(params["classes"]))], "tiers": TIERS,
            "assumptions": {"m2_per_person": M2_PER_PERSON, "living_share": LIVING_SHARE, "persons_per_house": PERSONS_PER_HOUSE},
            "district_shapes": {d: [[[round(a, 5), round(b, 5)] for a, b in r[:: max(1, len(r) // 300)]] for r in rs] for d, rs in districts.items()},
            "source": "© участники OpenStreetMap, ODbL; оценка — ArchVision AI"}
    data = {"meta": meta, "cols": cols}
    FILE.write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")))
    log(f"готово: {len(cols['lat'])} зданий -> {FILE.name}, {FILE.stat().st_size // 1024} КБ")
    return meta


# ---------------- чтение для API ----------------
@lru_cache
def load() -> dict | None:
    if not FILE.exists():
        return None
    data = json.loads(gzip.decompress(FILE.read_bytes()).decode("utf-8"))
    arr = {k: np.asarray(v) for k, v in data["cols"].items()}
    arr.setdefault("lf", np.zeros(len(arr["lat"]), dtype=int))  # атлас, собранный до регрессии этажности
    meta = data["meta"]
    raw = float(arr["res"].sum())
    k = POPULATION_OFFICIAL / raw if raw > 0 else 1.0
    arr["res"] = arr["res"] * k  # калибровка под официальную численность (дазиметрический метод)
    meta["population"] = {"official": POPULATION_OFFICIAL, "source": POPULATION_SOURCE,
                          "estimated_raw": int(round(raw)), "factor": round(k, 3)}
    return {"meta": meta, "a": arr, "n": len(arr["lat"])}


def summary() -> dict | None:
    at = load()
    if not at:
        return None
    a, meta = at["a"], at["meta"]
    groups = meta["groups"]

    def block(mask):
        n = int(mask.sum())
        t = np.bincount(a["t"][mask], minlength=4)
        res = a["res"][mask]
        return {"buildings": n, "tiers": {meta["tiers"][i]: int(t[i]) for i in range(4)},
                "high_share": round(float(t[3] / n), 3) if n else 0,
                # высокий класс (индекс ≥ 60) в Алматы почти пуст (бетонная застройка, годы неизвестны) —
                # для карты и таблицы берём «повышенный + высокий» (индекс ≥ 40): он и различает районы
                "risk_share": round(float((t[2] + t[3]) / n), 5) if n else 0, "avg_index": round(float(a["ix"][mask].mean()), 1) if n else 0,
                "groups": {groups[i]: int(c) for i, c in enumerate(np.bincount(a["g"][mask], minlength=len(groups)))},
                "residents": int(round(float(res.sum()))), "residents_high": int(round(float(res[a["t"][mask] == 3].sum()))),
                "residents_risk": int(round(float(res[a["t"][mask] >= 2].sum()))),
                "with_levels": round(float(((a["lv"][mask] > 0) & (a["lf"][mask] == 0)).mean()), 3) if n else 0,
                "levels_ai": round(float(a["lf"][mask].mean()), 3) if n else 0,
                "avg_model_conf": round(float(a["gp"][mask].mean()) / 100, 3) if n else 0, "pounding": int(a["pd"][mask].sum())}
    city = block(np.ones(at["n"], dtype=bool))
    dists = [{"name": d, **block(a["d"] == i)} for i, d in enumerate(meta["districts"])]
    dists.sort(key=lambda r: -r["avg_index"])
    return {"meta": {k: v for k, v in meta.items() if k != "district_shapes"}, "city": city, "districts": dists}


def districts_geo() -> dict | None:
    at = load()
    return at["meta"]["district_shapes"] if at else None


def grid(cell_m: int = 600) -> list[dict] | None:
    at = load()
    if not at:
        return None
    a = at["a"]
    dlat = cell_m / 110_540
    dlon = cell_m / (111_320 * math.cos(math.radians(43.25)))
    gy = np.floor(a["lat"] / dlat).astype(int)
    gx = np.floor(a["lon"] / dlon).astype(int)
    keys = gy * 100_000 + gx
    out = []
    order = np.argsort(keys)
    ks, starts = np.unique(keys[order], return_index=True)
    ends = list(starts[1:]) + [len(order)]
    for k, s, e in zip(ks, starts, ends):
        idx = order[s:e]
        if len(idx) < 3:
            continue
        y, x = divmod(int(k), 100_000)
        out.append({"lat": round((y + 0.5) * dlat, 5), "lon": round((x + 0.5) * dlon, 5), "n": int(len(idx)),
                    "ix": round(float(a["ix"][idx].mean()), 1), "high": round(float((a["t"][idx] == 3).mean()), 3),
                    "risk": round(float((a["t"][idx] >= 2).mean()), 3),
                    "res": int(round(float(a["res"][idx].sum())))})
    return out


def buildings_in(s: float, w: float, n: float, e: float, limit: int = 4000) -> dict | None:
    at = load()
    if not at:
        return None
    a = at["a"]
    m = (a["lat"] >= s) & (a["lat"] <= n) & (a["lon"] >= w) & (a["lon"] <= e)
    idx = np.where(m)[0]
    total = len(idx)
    if total > limit:
        idx = idx[np.argsort(-a["ix"][idx])][:limit]  # при большом охвате — самые рискованные
    g = at["meta"]["groups"]
    return {"total": int(total), "shown": int(len(idx)), "items": [
        {"lat": float(a["lat"][i]), "lon": float(a["lon"][i]), "t": int(a["t"][i]), "ix": int(a["ix"][i]), "lv": int(a["lv"][i]), "lf": int(a["lf"][i]),
         "g": g[int(a["g"][i])], "gp": int(a["gp"][i]), "vc": "ABCDEF"[int(a["vc"][i])], "pd": int(a["pd"][i])} for i in idx]}


def contains(lat, lon, polys) -> bool:  # для тестов
    return _point_in(polys, lat, lon)

