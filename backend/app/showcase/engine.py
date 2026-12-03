"""Каталог примеров: всемирно известные объекты, разобранные тем же движком, что и загрузки пользователей.

Свидетельства собираются из снимков открытых источников, сохранённых в репозитории:
- objects.json — Wikidata (архитекторы, годы, стиль, высота, материалы, охранный статус), Wikipedia, Commons;
- osm/<slug>.json — окружение из OpenStreetMap для генплана и контура здания;
- поле curated — редакционная справка GASA Vision (вес 0.7, всегда подписана как справка).
Дальше работают общие fusion.fuse_all и m5_seismic.assess — никакой отдельной «демо-логики».
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

from ..fusion import EvidenceIn, FusedClaim, fuse_all, overall_confidence, weakest_attribute
from ..pipeline import m5_seismic
from ..pipeline.m2_geo import _dist_m
from ..seed import DEMO_ZONES
from ..serialize import STATUS_LABELS, value_label
from ..vocab import ATTRIBUTES, SOURCE_DEFAULTS

DIR = Path(__file__).resolve().parent
RELIABILITY = {k: r for k, (_, r) in SOURCE_DEFAULTS.items()}


@lru_cache
def _objects() -> list[dict]:
    return json.loads((DIR / "objects.json").read_text(encoding="utf-8"))


@lru_cache
def _osm(slug: str) -> dict | None:
    p = DIR / "osm" / f"{slug}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _year(t: str | None) -> int | None:
    if not t:
        return None
    try:
        return int(t.lstrip("+")[:4])
    except ValueError:
        return None


# ---------- геометрия контура ----------
def _to_xy(geom: list, lat0: float, lon0: float) -> list[tuple[float, float]]:
    k = math.cos(math.radians(lat0))
    return [((lon - lon0) * 111_320 * k, (lat - lat0) * 110_540) for lat, lon in geom]


def _area(xy) -> float:
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1]))) / 2


def _contains(xy, x=0.0, y=0.0) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1:
            inside = not inside
    return inside


def _min_rect(xy) -> tuple[float, float]:
    """Габариты минимального описанного прямоугольника (перебор направлений рёбер)."""
    best = (math.inf, 0.0, 0.0)
    for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1]):
        a = math.atan2(y2 - y1, x2 - x1)
        c, s = math.cos(a), math.sin(a)
        us = [x * c + y * s for x, y in xy]
        vs = [-x * s + y * c for x, y in xy]
        w, h = max(us) - min(us), max(vs) - min(vs)
        if w * h < best[0]:
            best = (w * h, w, h)
    return (max(best[1], best[2]), min(best[1], best[2]))


def _shape_hint(xy) -> tuple[str, float]:
    """Форма плана по контуру: заполнение описанного прямоугольника и число вершин."""
    a = _area(xy)
    L, W = _min_rect(xy)
    fill = a / (L * W) if L * W else 0
    n = len(xy)
    if fill > 0.9 and n <= 6:
        return "rectangular", 0.7
    if fill > 0.55 and n <= 10:
        return "L", 0.45
    return "irregular", 0.55


def target_footprint(slug: str) -> dict | None:
    """Здание, контур которого содержит точку Wikidata; иначе — ближайшее к ней."""
    data = _osm(slug)
    if not data:
        return None
    lat0, lon0 = data["center"]
    best, best_d = None, math.inf
    for f in data["features"]:
        if f["k"] != "building" or len(f["geom"]) < 4:
            continue
        xy = _to_xy(f["geom"], lat0, lon0)
        if xy[0] == xy[-1]:
            xy = xy[:-1]
        area = _area(xy)
        if area < 20:
            continue
        if _contains(xy):
            d = -area  # среди содержащих точку — самый крупный контур
        else:
            cx, cy = sum(x for x, _ in xy) / len(xy), sum(y for _, y in xy) / len(xy)
            d = math.hypot(cx, cy)
            if d > 90:
                continue
        if d < best_d:
            best, best_d = (f, xy, area), d
    if not best:
        return None
    f, xy, area = best
    L, W = _min_rect(xy)
    shape, p = _shape_hint(xy)
    return {"id": f["id"], "name": f.get("name"), "levels": f.get("levels"), "area_m2": round(area),
            "length_m": round(L, 1), "width_m": round(W, 1), "vertices": len(xy), "shape": shape,
            "shape_p": p, "contains_point": best_d < 0}


# ---------- свидетельства ----------
def _ev(attr, value, src, module, p, excerpt=""):
    return EvidenceIn(attribute=attr, value=value, source_kind=src, module=module, module_confidence=p, excerpt=excerpt)


def _structure_from_materials(o: dict) -> tuple[str, float] | None:
    m = " ".join(o.get("materials", []) + o.get("instance_of", [])).lower()
    if "деревян" in m or m.strip() == "древесина":
        return "timber", 0.8
    if "кирпич" in m:
        return "masonry_unreinforced", 0.6
    if "камень" in m and "бетон" in m:
        return "hybrid_masonry_rc", 0.5
    if "железобетон" in m:
        return "rc_frame", 0.4
    if "бетон" in m:
        return "rc_frame", 0.35
    if "сталь" in m:
        return "steel_frame", 0.4
    return None


def evidence_for(o: dict) -> tuple[list[EvidenceIn], dict, dict | None]:
    q = f"Wikidata {o['qid']}"
    ev: list[EvidenceIn] = []
    lat, lon = o["coords"]["lat"], o["coords"]["lon"]
    ev.append(_ev("location", f"{lat:.5f}, {lon:.5f}", "wikidata", "M3", 0.95, f"{q}, P625"))
    if o.get("architects"):
        ev.append(_ev("architect", ", ".join(o["architects"]), "wikidata", "M3", 0.95, f"{q}, P84"))
    year = _year(o.get("inception")) or _year(o.get("opening"))
    if year:
        ev.append(_ev("year_built", year, "wikidata", "M3", 0.9, f"{q}, P571/P1619 (начало или открытие)"))
    if o.get("styles"):
        ev.append(_ev("style", ", ".join(o["styles"]), "wikidata", "M3", 0.9, f"{q}, P149"))
    if o.get("height_m"):
        ev.append(_ev("height_m", o["height_m"], "wikidata", "M3", 0.95, f"{q}, P2048"))
    if o.get("floors"):
        ev.append(_ev("floors", o["floors"], "wikidata", "M3", 0.9, f"{q}, P1101"))
    if o.get("materials"):
        ev.append(_ev("materials", ", ".join(o["materials"]), "wikidata", "M3", 0.9, f"{q}, P186"))
    if o.get("heritage"):
        ev.append(_ev("heritage", "; ".join(o["heritage"]), "wikidata", "M3", 0.95, f"{q}, P1435"))
    ev.append(_ev("name", o["name_full_ru"], "wikidata", "M3", 0.95, q))
    if s := _structure_from_materials(o):
        ev.append(_ev("structural_system", s[0], "wikidata", "M3", s[1],
                      f"Вывод по материалам и типу объекта в Wikidata: {', '.join(o.get('materials') or o.get('instance_of'))}"))

    fp = target_footprint(o["slug"])
    if fp:
        src = f"OSM {fp['id']}" + ("" if fp["contains_point"] else " (ближайший контур)")
        p = 0.95 if fp["contains_point"] else 0.6
        if fp["contains_point"]:
            ev.append(_ev("location", f"{lat:.5f}, {lon:.5f}", "osm", "M2", 0.95, f"{src}: точка Wikidata внутри контура здания"))
        ev.append(_ev("footprint_area_m2", fp["area_m2"], "osm", "M2", p, f"{src}: площадь по контуру"))
        ev.append(_ev("plan_shape", fp["shape"], "osm", "M2", fp["shape_p"] * p,
                      f"{src}: {fp['vertices']} вершин, габариты {fp['length_m']}×{fp['width_m']} м"))
        if fp.get("levels") and str(fp["levels"]).isdigit():
            ev.append(_ev("floors", int(fp["levels"]), "osm", "M2", 0.8 * p, f"{src}: building:levels"))

    for attr, c in (o.get("curated") or {}).items():
        a = "year_built" if attr == "opening_year" else attr
        ev.append(_ev(a, c["value"], "curated", "ref", 1.0, c.get("note", "Редакционная справка")))

    zones = [type("Z", (), {"lat": z[1], "lon": z[2], "radius_km": z[3], "intensity": z[4], "place": z[0],
                            "source_code": "demo", "note": "Демо-точка, не официальная карта ОСР"}) for z in DEMO_ZONES]
    hz_ev, hazard = m5_seismic.hazard_evidence(zones, lat, lon)
    for e in hz_ev:
        ev.append(EvidenceIn(attribute=e["attribute"], value=e["value"], source_kind=e["source_kind"],
                             module=e["module"], module_confidence=e["module_confidence"], excerpt=e["excerpt"]))
    return ev, hazard, fp


def _claim_dict(fc: FusedClaim) -> dict:
    return {
        "attribute": fc.attribute, "label": ATTRIBUTES.get(fc.attribute, (fc.attribute,))[0],
        "value": fc.value, "value_label": value_label(fc.attribute, fc.value),
        "alternatives": [{**a, "value_label": value_label(fc.attribute, a["value"])} for a in fc.alternatives],
        "confidence": fc.confidence, "status": fc.status, "status_label": STATUS_LABELS[fc.status],
        "explanation": fc.explanation,
        "evidence": [{"source_kind": e.source_kind, "source_title": SOURCE_DEFAULTS.get(e.source_kind, (e.source_kind,))[0],
                      "reliability": RELIABILITY.get(e.source_kind, 0.5), "module": e.module, "value": e.value,
                      "value_label": value_label(fc.attribute, e.value), "module_confidence": e.module_confidence,
                      "weight": round(w, 3), "excerpt": e.excerpt} for e, w in fc.evidence],
    }


ORDER = ["name", "architect", "year_built", "style", "structural_system", "materials", "height_m", "floors",
         "plan_shape", "footprint_area_m2", "building_type", "heritage", "location", "seismic_intensity"]


@lru_cache
def analyze(slug: str) -> dict | None:
    o = next((x for x in _objects() if x["slug"] == slug), None)
    if not o:
        return None
    ev, hazard, fp = evidence_for(o)
    fused = fuse_all(ev, RELIABILITY)
    s = m5_seismic.assess(fused, hazard)
    claims = sorted(fused.values(), key=lambda c: ORDER.index(c.attribute) if c.attribute in ORDER else 99)
    return {
        **{k: o[k] for k in ("slug", "qid", "name_ru", "name_full_ru", "name_en", "city", "country", "coords",
                              "wiki_ru", "extract_ru", "photos", "plan", "notes")},
        "architects": o.get("architects") or ([o["curated"]["architect"]["value"]] if "architect" in o.get("curated", {}) else []),
        "year": _year(o.get("inception")) or _year(o.get("opening")) or (o.get("curated", {}).get("opening_year") or {}).get("value"),
        "overall_confidence": overall_confidence(fused),
        "weakest_attribute": weakest_attribute(fused),
        "claims": [_claim_dict(c) for c in claims],
        "footprint": fp,
        "risk": {"tier": s.tier, "tier_label": m5_seismic.TIER_LABELS[s.tier], "vulnerability_class": s.vulnerability_class,
                 "confidence": s.confidence, "hazard": s.hazard, "status": "screening", "missing": s.missing,
                 "factors": s.factors},
        "sources": {"wikidata": f"https://www.wikidata.org/wiki/{o['qid']}", "osm_license": "ODbL, © участники OpenStreetMap",
                    "osm_retrieved": (_osm(slug) or {}).get("retrieved")},
    }


def list_objects() -> list[dict]:
    out = []
    for o in _objects():
        a = analyze(o["slug"])
        out.append({k: a[k] for k in ("slug", "name_ru", "name_en", "city", "country", "architects", "year",
                                      "overall_confidence")} | {"photo": a["photos"][0], "risk_tier": a["risk"]["tier"],
                                                                  "vulnerability_class": a["risk"]["vulnerability_class"]})
    return out


def site_plan(slug: str) -> dict | None:
    return _osm(slug)
