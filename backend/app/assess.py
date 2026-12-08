"""Оценка любого здания по точке на карте: контур и теги из OpenStreetMap + ИИ-модель + сейсмический скрининг.

Результат — карточка критериев (что повышает риск, что снижает, чего не хватает) и итоговый класс
предварительного скрининга. Это не инженерное заключение: так же, как методики быстрого визуального
обследования (например, FEMA P-154), оценка нужна, чтобы решить, какие здания обследовать первыми.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ml, ml_regression
from .catalog_service import _area, _contains, _min_rect, _shape_hint, _to_xy, claim_dict, structure_from_materials, zones_of
from .config import settings
from .fusion import EvidenceIn, fuse_all
from .catalog_models import CatalogObject
from .ml_service import active_params
from .models import SeismicZone  # noqa: F401
from .pipeline import m5_seismic
from .pipeline.m2_geo import OSM_BUILDING_TYPES
from .vocab import SOURCE_DEFAULTS, STRUCTURAL_SYSTEMS

RELIABILITY = {k: r for k, (_, r) in SOURCE_DEFAULTS.items()}
MATERIAL_RU = {"brick": "кирпич", "concrete": "бетон", "reinforced_concrete": "железобетон", "panel": "железобетон",
               "glass": "стекло", "stone": "камень", "wood": "древесина", "timber_framing": "древесина",
               "metal": "сталь", "steel": "сталь", "plaster": "", "adobe": "глина", "mud": "глина"}
STRUCTURE_TAG = {"concrete": "rc_frame", "reinforced_concrete": "rc_frame", "panel": "precast_panel", "brick": "masonry_unreinforced",
                 "masonry": "masonry_unreinforced", "steel": "steel_frame", "steel_frame": "steel_frame", "wood": "timber",
                 "timber_frame": "timber", "adobe": "adobe"}
CLICK_MIN_VULN_CONF = 0.15  # при оценке по карте конструкция почти всегда гипотеза модели — показываем её честно


class AssessError(ValueError):
    pass


def _num(v: str | None) -> float | None:
    if not v:
        return None
    m = re.search(r"\d+(?:[.,]\d+)?", str(v))
    return float(m.group(0).replace(",", ".")) if m else None


def _year(v: str | None) -> int | None:
    m = re.search(r"(1[0-9]\d\d|20[0-4]\d)", v or "")
    return int(m.group(1)) if m else None


def _seg_dist(p, a, b) -> float:
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def poly_distance(a: list, b: list) -> float:
    """Минимальное расстояние между контурами (по вершинам и рёбрам), м."""
    ea = list(zip(a, a[1:] + a[:1]))
    eb = list(zip(b, b[1:] + b[:1]))
    return min(min(_seg_dist(p, *e) for p in a for e in eb), min(_seg_dist(p, *e) for p in b for e in ea))


def _ring(f, lat0, lon0):
    xy = _to_xy(f["geom"], lat0, lon0)
    return xy[:-1] if len(xy) > 1 and xy[0] == xy[-1] else xy


def find_target(site: dict, lat: float, lon: float):
    best, best_d, inside = None, math.inf, []
    for f in site["features"]:
        if f["k"] != "building" or len(f["geom"]) < 4:
            continue
        xy = _ring(f, lat, lon)
        if len(xy) < 3 or _area(xy) < 15:
            continue
        if _contains(xy):
            inside.append((f, xy))
            continue
        d = min(math.hypot(x, y) for x, y in xy)
        if d < best_d:
            best, best_d = (f, xy), d
    if inside:  # под точкой несколько контуров (киоск у входа, пристройка) — берём основной корпус
        f, xy = max(inside, key=lambda fx: _area(fx[1]))
        return f, xy, 0.0
    if best and best_d <= 25:
        return best[0], best[1], best_d
    raise AssessError("В этой точке нет здания в OpenStreetMap. Нажмите точнее на крышу дома.")


def _levels_of(f) -> float | None:
    t = f.get("tags") or {}
    return _num(t.get("building:levels") or f.get("levels"))


def _height_of(f) -> float | None:
    t = f.get("tags") or {}
    h = _num(t.get("height"))
    if h:
        return h
    lv = _levels_of(f)
    return lv * 3.2 if lv else None


def criteria_block(key, title, value, impact, confidence, source, explanation):
    return {"key": key, "title": title, "value": value, "impact": impact, "confidence": round(confidence, 2),
            "source": source, "explanation": explanation}


def assess_site(db: Session, site: dict, lat: float, lon: float, address: str | None = None, overrides: dict | None = None) -> dict:
    """overrides — уточнения пользователя: levels, year, material (код OSM), height."""
    ov = {k: v for k, v in (overrides or {}).items() if v not in (None, '')}
    f, xy, miss = find_target(site, lat, lon)
    tags = f.get("tags") or {}
    lat0, lon0 = lat, lon
    area = _area(xy)
    L, W = _min_rect(xy)
    shape, shape_p = _shape_hint(xy)
    levels = _levels_of(f)
    height_tag = _num(tags.get("height"))
    height = height_tag or (levels * 3.2 if levels else None)
    year = _year(tags.get("start_date"))
    if "levels" in ov:
        levels = float(ov["levels"])
        height = float(ov["height"]) if "height" in ov else levels * 3.2
        height_tag = float(ov["height"]) if "height" in ov else height_tag
    elif "height" in ov:
        height = height_tag = float(ov["height"])
    if "year" in ov:
        year = int(ov["year"])
    btype = OSM_BUILDING_TYPES.get(tags.get("building", ""))
    mat_tag = ov.get("material") or tags.get("building:material") or ""
    materials = [MATERIAL_RU.get(mat_tag, "")] if MATERIAL_RU.get(mat_tag) else []
    cx = sum(p[0] for p in xy) / len(xy)
    cy = sum(p[1] for p in xy) / len(xy)
    c_lat = lat0 + cy / 110_540
    c_lon = lon0 + cx / (111_320 * math.cos(math.radians(lat0)))
    osm_src = f"OSM {f['id']}"

    # ---- ИИ: этажности нет ни в OSM, ни от пользователя — оцениваем регрессией (kNN по зданиям Алматы)
    floors_ai = None
    if not levels and not height and ml_regression.in_area(c_lat, c_lon):
        floors_ai = ml_regression.predict_floors(c_lat, c_lon, area, tags.get("building"))
        if floors_ai:
            levels = float(floors_ai["floors"])

    # ---- окружение: соседи, плотность, открытые пространства, улицы
    neighbours, built, green_d, road_d, road_kind = [], 0.0, math.inf, math.inf, None
    for g in site["features"]:
        if g is f:
            continue
        gx = _ring(g, lat0, lon0) if g["k"] in ("building", "green", "water") else _to_xy(g["geom"], lat0, lon0)
        if len(gx) < 2:
            continue
        if g["k"] == "building" and len(gx) >= 3:
            d = poly_distance(xy, gx)
            ccx, ccy = sum(p[0] for p in gx) / len(gx), sum(p[1] for p in gx) / len(gx)
            if math.hypot(ccx - cx, ccy - cy) <= 100:
                built += _area(gx)
            if d <= 1.0:
                neighbours.append({"id": g["id"], "levels": _levels_of(g), "height": _height_of(g)})
        elif g["k"] == "green" and len(gx) >= 3:
            green_d = min(green_d, 0.0 if _contains(gx, cx, cy) else min(math.hypot(px - cx, py - cy) for px, py in gx))
        elif g["k"].startswith("road:"):
            d = min(_seg_dist((cx, cy), a, b) for a, b in zip(gx, gx[1:]))
            if d < road_d:
                road_d, road_kind = d, g["k"][5:]
    density = (built + area) / (math.pi * 100 ** 2)

    # ---- ИИ: прогноз несущей системы своей моделью
    feats = ml.featurize(year=year, height_m=height, floors=levels, area_m2=area, materials=materials,
                         building_type=btype, lat=c_lat)
    ap = active_params(db)
    pred = None
    if ap:
        version, params, _ = ap
        pred = {**ml.predict_for_city(params, feats), "version": version}
        pred["similar"] = ml.similar(params, feats, k=4)
        names = dict(db.execute(select(CatalogObject.slug, CatalogObject.name_ru)
                                .where(CatalogObject.slug.in_([s["slug"] for s in pred["similar"]]))).all())
        for s_ in pred["similar"]:
            s_["name_ru"] = names.get(s_["slug"], s_["slug"])

    # ---- свидетельства и слияние
    ev: list[EvidenceIn] = []

    def add(attr, value, src, module, p, excerpt):
        ev.append(EvidenceIn(attribute=attr, value=value, source_kind=src, module=module, module_confidence=p, excerpt=excerpt))

    add("location", f"{c_lat:.5f}, {c_lon:.5f}", "osm", "M2", 0.95 if miss == 0 else 0.7, f"{osm_src}: контур здания")
    add("footprint_area_m2", round(area), "osm", "M2", 0.95, f"{osm_src}: площадь по контуру")
    add("plan_shape", shape, "osm", "M2", shape_p, f"{osm_src}: {len(xy)} вершин, {L:.0f}×{W:.0f} м")
    def src_of(field, osm_note):
        return ("user_asserted", "user", 1.0, "Указано пользователем") if field in ov else ("osm", "M2", None, osm_note)
    if floors_ai:
        add("floors", int(levels), "ml_model", "ML", 0.8,
            f"Регрессия kNN по зданиям Алматы: ≈{floors_ai['raw']:.1f} эт. (средняя ошибка ±{floors_ai['mae']:.2f})")
    elif levels:
        s_, m_, p_, x_ = src_of("levels", f"{osm_src}: building:levels")
        add("floors", int(levels), s_, m_, p_ or 0.9, x_)
    if height_tag:
        s_, m_, p_, x_ = src_of("height", f"{osm_src}: height")
        add("height_m", round(height_tag, 1), s_, m_, p_ or 0.9, x_)
    elif height:
        add("height_m", round(height, 1), "osm", "M2", 0.5, f"Оценка: {int(levels)} эт. × 3,2 м")
    if year:
        s_, m_, p_, x_ = src_of("year", f"{osm_src}: start_date")
        add("year_built", year, s_, m_, p_ or 0.85, x_)
    if btype:
        add("building_type", btype, "osm", "M2", 0.8, f"{osm_src}: building={tags.get('building')}")
    if materials:
        s_, m_, p_, x_ = src_of("material", f"{osm_src}: building:material")
        add("materials", ", ".join(materials), s_, m_, p_ or 0.8, x_)
        if s := structure_from_materials(materials, []):
            add("structural_system", s[0], s_, m_, s[1], f"Вывод по материалу ({'указан пользователем' if 'material' in ov else 'OSM'}): {materials[0]}")
    if (st := STRUCTURE_TAG.get(tags.get("building:structure", ""))):
        add("structural_system", st, "osm", "M2", 0.85, f"{osm_src}: building:structure")
    if pred and not materials and not STRUCTURE_TAG.get(tags.get("building:structure", "")):  # модель — только когда материал неизвестен
        add("structural_system", pred["structural_system"], "ml_model", "ML", round(pred["probability"] * 0.9, 3),
            f"Модель v{pred['version']}: «{pred['label']}», p={pred['probability']:.2f}")
    if address:
        add("address", address, "nominatim", "M2", 0.9, "Обратное геокодирование")
    hz_ev, hazard = m5_seismic.hazard_evidence(zones_of(db), c_lat, c_lon)
    for e in hz_ev:
        add(e["attribute"], e["value"], e["source_kind"], e["module"], e["module_confidence"], e["excerpt"])
    fused = fuse_all(ev, RELIABILITY)

    pounding = None
    pound_risk = False
    if neighbours:
        own = levels or (height / 3.2 if height else None)
        diffs = [abs((n["levels"] or (n["height"] / 3.2 if n["height"] else 0)) - own) for n in neighbours
                 if own and (n["levels"] or n["height"])]
        pounding = {"count": len(neighbours), "max_level_diff": round(max(diffs), 1) if diffs else None}
        pound_risk = not diffs or max(diffs) >= 2
    s = m5_seismic.assess(fused, hazard, min_vuln_conf=CLICK_MIN_VULN_CONF, pounding=pound_risk)
    factors = list(s.factors)
    tier = s.tier
    index = s.hazard.get("index")
    ss_ = fused.get("structural_system")
    what_if = mix = None
    if index is not None and ss_ and ss_.value in m5_seismic.V_BASE:
        flags = {"irregular": any(x["code"] == "plan_irregularity" for x in factors),
                 "soft_storey": any(x["code"] == "soft_storey" for x in factors), "pounding": pound_risk}
        fl_used = levels or (height / 3.2 if height else None)
        # материал знает только модель (нет ни OSM, ни пользователя) — считаем ожидаемый ущерб по её вероятностям
        if pred and not materials and not STRUCTURE_TAG.get(tags.get("building:structure", "")):
            probs = {ml.GROUP_TO_SYSTEM[g]: p for g, p in pred["probabilities"].items()}
            mix = m5_seismic.mixture(probs, float(hazard["intensity"]), year, fl_used, **flags)
            index, tier = mix["index"], mix["tier"]
            s.hazard.update(index=index, mean_damage=mix["mean_damage"], v=mix["v"])
        what_if = m5_seismic.what_if(ss_.value, float(hazard["intensity"]), year, fl_used,
                                     mix={ml.GROUP_TO_SYSTEM[g]: p for g, p in pred["probabilities"].items()} if mix else None, **flags)
        what_if.update(system=ss_.value, year=year)

    # ---- карточка критериев
    C = []
    if hazard.get("status") == "ok":
        C.append(criteria_block("hazard", "Сейсмичность площадки", f"{hazard['intensity']} баллов", "raises" if hazard["intensity"] >= 8 else "neutral",
                                fused["seismic_intensity"].confidence, hazard.get("place", ""),
                                "Чем выше балльность района, тем сильнее ожидаемые колебания. Источник — справочник сейсмозон (в Алматы — демо-данные)."))
    else:
        C.append(criteria_block("hazard", "Сейсмичность площадки", "нет данных", "unknown", 0, "справочник зон",
                                "Точка не покрыта справочником сейсмозон. Добавьте зону в админке, чтобы получить класс риска."))
    ss = fused.get("structural_system")
    vc = m5_seismic.class_of_v(mix["v"]) if mix else s.vulnerability_class  # при неизвестном материале — по средней V
    C.append(criteria_block("structure", "Несущая система (ИИ)", STRUCTURAL_SYSTEMS.get(ss.value, ss.value) if ss else "не определена",
                            "unknown" if not vc else "raises" if vc in "AB" else "lowers" if vc in "DEF" else "neutral",
                            ss.confidence if ss else 0, "модель ArchVision" + (" + OSM" if materials else ""),
                            f"Класс уязвимости EMS-98: {vc}." if vc else "Недостаточно признаков, чтобы оценить конструкцию."))
    fx = {x["code"]: x for x in factors}
    def dv_word(f):  # поправка индекса уязвимости простыми словами
        return "" if not f else f" Поправка к индексу уязвимости: {f['severity'] / 100:+.2f}."
    era_f = fx.get("pre_code_era") or fx.get("code_era")
    if year:
        C.append(criteria_block("era", "Год постройки и нормы", str(year),
                                "raises" if era_f and era_f["severity"] > 0 else "lowers" if era_f else "neutral",
                                fused["year_built"].confidence, osm_src,
                                (era_f["note"] + "." if era_f else "Эпоха норм не меняет оценку для этого типа конструкции.") + dv_word(era_f)))
    else:
        C.append(criteria_block("era", "Год постройки и нормы", "неизвестен", "unknown", 0, "OSM",
                                "Год не указан в OpenStreetMap. Эпоха норм сильно влияет на оценку — уточните год, и индекс пересчитается."))
    h_f = fx.get("tall_masonry") or fx.get("height")
    C.append(criteria_block("height", "Этажность и высота",
                            f"{int(levels)} эт." + (f", {height:.0f} м" if height else "") if levels else (f"{height:.0f} м" if height else "неизвестно"),
                            "raises" if h_f and h_f["severity"] > 0 else "lowers" if h_f else ("unknown" if not levels and not height else "neutral"),
                            fused["floors"].confidence if "floors" in fused else 0.3, "оценка ИИ (регрессия)" if floors_ai else osm_src,
                            ("Этажности нет в OpenStreetMap — её оценила модель по похожим зданиям этого квартала "
                             f"(≈{floors_ai['raw']:.1f} эт., ошибка в среднем ±{floors_ai['mae']:.2f}). Уточните, если знаете точно. " if floors_ai else "")
                            + (h_f["note"].capitalize().rstrip(".") + "." if h_f else "Этажность влияет на период собственных колебаний здания.") + dv_word(h_f)))
    C.append(criteria_block("plan", "Форма плана", {"rectangular": "Прямоугольная", "L": "Г-образная", "irregular": "Сложная"}[shape],
                            "raises" if any(x["code"] == "plan_irregularity" for x in factors) else "neutral" if shape == "rectangular" else "unknown",
                            shape_p, osm_src, f"Габариты {L:.0f}×{W:.0f} м. Сложный или Г-образный план вызывает кручение при колебаниях."))
    C.append(criteria_block("pounding", "Примыкание соседних зданий",
                            f"{pounding['count']} примыкающих" if pounding else "отдельно стоящее",
                            "raises" if any(x["code"] == "pounding" for x in factors) else "lowers" if not pounding else "neutral", 0.8, "OSM, контуры соседей",
                            "Здания разной высоты без антисейсмического шва могут ударяться друг о друга." if pounding
                            else "Отдельно стоящее здание не рискует соударением с соседями."))
    C.append(criteria_block("size", "Пятно застройки", f"{area:,.0f} м²".replace(",", " "), "neutral", 0.95, osm_src,
                            f"Минимальный описанный прямоугольник {L:.1f} × {W:.1f} м."))
    C.append(criteria_block("density", "Плотность застройки (100 м)", f"{density * 100:.0f}%",
                            "raises" if density > 0.45 else "neutral", 0.8, "OSM, контуры зданий",
                            "Плотная застройка затрудняет эвакуацию и работу спасателей." if density > 0.45 else "Плотность умеренная."))
    C.append(criteria_block("evacuation", "Пути эвакуации",
                            ("сквер/парк в " + (f"{green_d:.0f} м" if green_d > 0 else "пределах участка") if green_d < 400 else "открытых пространств рядом не найдено")
                            + (f"; улица ({road_kind}) в {road_d:.0f} м" if road_d < 400 else ""),
                            "lowers" if green_d < 150 else "raises" if green_d >= 400 else "neutral", 0.7, "OSM",
                            "Безопасное открытое место поблизости — ключевой фактор при эвакуации после толчков."))

    return {
        "osm_id": f["id"], "name": tags.get("name") or f.get("name"), "address": address,
        "center": {"lat": round(c_lat, 6), "lon": round(c_lon, 6)},
        "footprint": [[round(la, 6), round(lo, 6)] for la, lo in f["geom"]],
        "tags": tags, "area_m2": round(area), "dims": [round(L, 1), round(W, 1)], "levels": levels, "levels_ai": floors_ai, "height_m": height, "year": year,
        "criteria": C,
        "risk": {"tier": tier, "tier_label": m5_seismic.TIER_LABELS[tier], "index": index, "vulnerability_class": vc,
                 "confidence": s.confidence, "hazard": s.hazard, "factors": factors, "missing": s.missing, "status": "screening",
                 "what_if": what_if, "mixture": mix["weights"] if mix else None},
        "ml": None if not pred else {**{k: pred[k] for k in ("group", "label", "probability", "probabilities", "knn_group",
                                                               "tree_group", "mlp_group", "contributions", "version") if k in pred},
                                     "domain_note": ml.DOMAIN_NOTE if pred.get("domain_adjusted") else None},
        "similar": pred["similar"] if pred else [],
        "claims": [claim_dict(c) for c in fused.values()],
        "assessed_at": datetime.now(timezone.utc).isoformat(), "overrides": ov,
    }


def reverse_address(lat: float, lon: float) -> str | None:
    if settings.offline:
        return None
    try:
        r = httpx.get(f"{settings.nominatim_url}/reverse", params={"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 18,
                                                                  "accept-language": "ru"},
                      headers={"User-Agent": settings.http_user_agent}, timeout=10)
        r.raise_for_status()
        a = r.json().get("address", {})
        parts = [a.get("road"), a.get("house_number"), a.get("city") or a.get("town") or a.get("village")]
        return ", ".join(p for p in parts if p) or r.json().get("display_name")
    except httpx.HTTPError:
        return None
