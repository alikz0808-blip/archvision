"""Каталог: разбор объектов из БД тем же движком (fusion + M5), что и для загрузок пользователей.

Свидетельства берутся из полей объекта с учётом их происхождения (field_sources):
- «wikidata» — значение импортировано из Wikidata (вес 0.8);
- «editor»   — введено редактором вручную или по справке (вес 0.7, «редакционная справка»);
плюс контур и окружение OSM из site_plans и опорные точки сейсмичности из seismic_zones.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from sqlalchemy import event, select
from sqlalchemy.orm import Session, undefer

from .catalog_models import Architect, CatalogObject, CatalogPhoto, SitePlan, Style
from .fusion import EvidenceIn, FusedClaim, fuse_all, overall_confidence, weakest_attribute
from .models import SeismicZone
from .pipeline import m5_seismic
from .serialize import STATUS_LABELS, value_label
from .vocab import ATTRIBUTES, SOURCE_DEFAULTS

DATA_DIR = Path(__file__).resolve().parent / "showcase"
RELIABILITY = {k: r for k, (_, r) in SOURCE_DEFAULTS.items()}
EDITABLE_FIELDS = {"name_ru", "name_full_ru", "name_en", "city", "country", "lat", "lon", "year", "height_m", "floors",
                   "structural_system", "structural_note", "building_type", "materials", "heritage", "extract_ru",
                   "wiki_ru", "notes", "architects", "styles"}
SOURCED_FIELDS = {"architects", "styles", "year", "height_m", "floors", "materials", "heritage", "structural_system",
                  "building_type", "lat", "name_full_ru"}


# ---------------- геометрия контура (генплан) ----------------
def _to_xy(geom, lat0, lon0):
    k = math.cos(math.radians(lat0))
    return [((lon - lon0) * 111_320 * k, (lat - lat0) * 110_540) for lat, lon in geom]


def _area(xy):
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1]))) / 2


def _contains(xy, x=0.0, y=0.0):
    inside = False
    for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-12) + x1:
            inside = not inside
    return inside


def _min_rect(xy):
    best = (math.inf, 0.0, 0.0)
    for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1]):
        a = math.atan2(y2 - y1, x2 - x1)
        c, s = math.cos(a), math.sin(a)
        us = [x * c + y * s for x, y in xy]
        vs = [-x * s + y * c for x, y in xy]
        w, h = max(us) - min(us), max(vs) - min(vs)
        if w * h < best[0]:
            best = (w * h, w, h)
    return max(best[1], best[2]), min(best[1], best[2])


def _shape_hint(xy):
    a = _area(xy)
    L, W = _min_rect(xy)
    fill = a / (L * W) if L * W else 0
    # «заполненность» описанного прямоугольника: у прямоугольника ≈1, у Г-образного ≈0.6–0.8, у сложных форм меньше
    if fill >= 0.88:
        return "rectangular", 0.7
    if fill >= 0.6:
        return "L", 0.45
    return "irregular", 0.55


def footprint(site: dict | None) -> dict | None:
    """Здание, контур которого содержит точку объекта; иначе — ближайшее (до 90 м)."""
    if not site:
        return None
    lat0, lon0 = site["center"]
    best, best_d = None, math.inf
    for f in site["features"]:
        if f["k"] != "building" or len(f["geom"]) < 4:
            continue
        xy = _to_xy(f["geom"], lat0, lon0)
        if xy[0] == xy[-1]:
            xy = xy[:-1]
        area = _area(xy)
        if area < 20:
            continue
        if _contains(xy):
            d = -area
        else:
            d = math.hypot(sum(x for x, _ in xy) / len(xy), sum(y for _, y in xy) / len(xy))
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


# ---------------- свидетельства ----------------
def _ev(attr, value, src, module, p, excerpt=""):
    return EvidenceIn(attribute=attr, value=value, source_kind=src, module=module, module_confidence=p, excerpt=excerpt)


def structure_from_materials(materials: list[str], instance_of: list[str]) -> tuple[str, float] | None:
    m = " ".join(materials + instance_of).lower()
    if "деревян" in m or m.strip() == "древесина":
        return "timber", 0.8
    if "кирпич" in m:
        return "masonry_unreinforced", 0.6
    if ("камень" in m or "мрамор" in m) and "бетон" in m:
        return "hybrid_masonry_rc", 0.5
    if "камень" in m or "мрамор" in m or "известняк" in m or "гранит" in m:
        return "masonry_unreinforced", 0.5
    if "сырец" in m or "глина" in m or "саман" in m:
        return "adobe", 0.7
    if "железобетон" in m:
        return "rc_frame", 0.4
    if "бетон" in m:
        return "rc_frame", 0.35
    if "сталь" in m or "чугун" in m or "железо" in m:
        return "steel_frame", 0.45
    return None


def evidence_for(o: CatalogObject, zones: list, site: dict | None, ml_prediction: dict | None = None):
    fs = o.field_sources or {}
    q = f"Wikidata {o.qid}" if o.qid else "каталог"

    def src(field):  # источник поля: Wikidata (r 0.8) или редакционная справка (r 0.7)
        return ("wikidata", "M3", q) if fs.get(field, "wikidata" if o.qid else "editor") == "wikidata" and o.qid \
            else ("curated", "ref", "Редакционная справка")

    ev: list[EvidenceIn] = []
    s_, m_, x_ = src("lat")
    ev.append(_ev("location", f"{o.lat:.5f}, {o.lon:.5f}", s_, m_, 0.95, f"{x_}, координаты"))
    if o.architects:
        s_, m_, x_ = src("architects")
        ev.append(_ev("architect", ", ".join(a.name for a in o.architects), s_, m_, 0.95, f"{x_}, архитектор"))
    if o.year:
        s_, m_, x_ = src("year")
        ev.append(_ev("year_built", o.year, s_, m_, 0.9, f"{x_}, год начала или открытия"))
    if o.styles:
        s_, m_, x_ = src("styles")
        ev.append(_ev("style", ", ".join(s.name for s in o.styles), s_, m_, 0.9, f"{x_}, стиль"))
    if o.height_m:
        s_, m_, x_ = src("height_m")
        ev.append(_ev("height_m", o.height_m, s_, m_, 0.95, f"{x_}, высота"))
    if o.floors:
        s_, m_, x_ = src("floors")
        ev.append(_ev("floors", o.floors, s_, m_, 0.9, f"{x_}, этажность"))
    if o.materials:
        s_, m_, x_ = src("materials")
        ev.append(_ev("materials", ", ".join(o.materials), s_, m_, 0.9, f"{x_}, материалы"))
    if o.heritage:
        s_, m_, x_ = src("heritage")
        ev.append(_ev("heritage", "; ".join(o.heritage), s_, m_, 0.95, f"{x_}, охранный статус"))
    ev.append(_ev("name", o.name_full_ru or o.name_ru, *src("name_full_ru")[:2], 0.95, q))
    if s := structure_from_materials(o.materials or [], o.instance_of or []):
        ev.append(_ev("structural_system", s[0], "wikidata" if o.qid else "curated", "M3", s[1],
                      f"Вывод по материалам и типу объекта: {', '.join(o.materials or o.instance_of)}"))
    if o.structural_system:
        ev.append(_ev("structural_system", o.structural_system, "curated", "ref", 1.0,
                      o.structural_note or "Редакционная справка"))
    if o.building_type:
        ev.append(_ev("building_type", o.building_type, "curated", "ref", 1.0, "Редакционная справка"))
    if ml_prediction and ml_prediction.get("structural_system"):
        p = ml_prediction["probability"]
        ev.append(_ev("structural_system", ml_prediction["structural_system"], "ml_model", "ML", p,
                      f"Модель v{ml_prediction['version']} ({ml_prediction['algorithm']}): «{ml_prediction['label']}» с вероятностью {p:.2f}"))

    fp = footprint(site)
    if fp:
        where = f"OSM {fp['id']}" + ("" if fp["contains_point"] else " (ближайший контур)")
        p = 0.95 if fp["contains_point"] else 0.6
        if fp["contains_point"]:
            ev.append(_ev("location", f"{o.lat:.5f}, {o.lon:.5f}", "osm", "M2", 0.95, f"{where}: точка внутри контура здания"))
        ev.append(_ev("footprint_area_m2", fp["area_m2"], "osm", "M2", p, f"{where}: площадь по контуру"))
        ev.append(_ev("plan_shape", fp["shape"], "osm", "M2", fp["shape_p"] * p,
                      f"{where}: {fp['vertices']} вершин, габариты {fp['length_m']}×{fp['width_m']} м"))
        if fp.get("levels") and str(fp["levels"]).isdigit():
            ev.append(_ev("floors", int(fp["levels"]), "osm", "M2", 0.8 * p, f"{where}: building:levels"))

    hz_ev, hazard = m5_seismic.hazard_evidence(zones, o.lat, o.lon)
    for e in hz_ev:
        ev.append(EvidenceIn(attribute=e["attribute"], value=e["value"], source_kind=e["source_kind"],
                             module=e["module"], module_confidence=e["module_confidence"], excerpt=e["excerpt"]))
    return ev, hazard, fp


def claim_dict(fc: FusedClaim) -> dict:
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


def photo_dict(p: CatalogPhoto) -> dict:
    return {"id": p.id, "kind": p.kind, "file": p.file, "url": p.url, "page": p.page, "author": p.author,
            "license": p.license, "license_url": p.license_url, "w": p.w, "h": p.h}


def load_site(db: Session, o: CatalogObject) -> dict | None:
    pre = db.info.get("site_plans")
    if pre is not None and o.id in pre:
        return pre[o.id]
    sp = db.get(SitePlan, o.id)
    return sp.data if sp else None


def prefetch_for_list(db: Session, objects: list[CatalogObject]) -> None:
    """Для списков: генпланы всех объектов одним запросом, вместо двух запросов на объект.
    Живёт в db.info до конца запроса (или до первой записи, см. _forget_prefetch)."""
    ids = [o.id for o in objects]
    found = {sp.object_id: sp.data for sp in db.scalars(
        select(SitePlan).where(SitePlan.object_id.in_(ids)).options(undefer(SitePlan.data)))} if ids else {}
    db.info["site_plans"] = {i: found.get(i) for i in ids}


def zones_of(db: Session) -> list:
    if "zones" not in db.info:
        db.info["zones"] = list(db.scalars(select(SeismicZone)))
    return db.info["zones"]


@event.listens_for(Session, "after_flush")
def _forget_prefetch(session: Session, _ctx) -> None:
    """После любой записи данные могли поменяться — заново читаем зоны, генпланы и активную модель."""
    for k in ("zones", "site_plans", "active_model_id"):
        session.info.pop(k, None)


_cache: dict = {}


def analyze(db: Session, o: CatalogObject, ml_prediction: dict | None = None) -> dict:
    """Полный разбор объекта. Кешируется по времени изменения объекта, зон и активной модели."""
    zones = zones_of(db)
    key = (o.id, o.updated_at.isoformat() if o.updated_at else "", len(zones),
           sum(z.id * z.intensity for z in zones), (ml_prediction or {}).get("version"))
    if key in _cache:
        return _cache[key]
    site = load_site(db, o)
    ev, hazard, fp = evidence_for(o, zones, site, ml_prediction)
    fused = fuse_all(ev, RELIABILITY)
    s = m5_seismic.assess(fused, hazard)
    claims = sorted(fused.values(), key=lambda c: ORDER.index(c.attribute) if c.attribute in ORDER else 99)
    out = {
        "id": o.id, "slug": o.slug, "qid": o.qid, "status": o.status, "name_ru": o.name_ru,
        "name_full_ru": o.name_full_ru or o.name_ru, "name_en": o.name_en, "city": o.city, "country": o.country,
        "coords": {"lat": o.lat, "lon": o.lon}, "wiki_ru": o.wiki_ru, "extract_ru": o.extract_ru,
        "photos": [photo_dict(p) for p in o.photos if p.kind == "photo"],
        "plan": next((photo_dict(p) for p in o.photos if p.kind == "plan"), None),
        "notes": o.notes or [], "architects": [{"id": a.id, "name": a.name} for a in o.architects],
        "styles": [{"id": s_.id, "name": s_.name} for s_ in o.styles],
        "year": o.year, "height_m": o.height_m, "floors": o.floors, "materials": o.materials or [],
        "structural_system": o.structural_system, "building_type": o.building_type,
        "overall_confidence": overall_confidence(fused), "weakest_attribute": weakest_attribute(fused),
        "claims": [claim_dict(c) for c in claims], "footprint": fp,
        "risk": {"tier": s.tier, "tier_label": m5_seismic.TIER_LABELS[s.tier], "vulnerability_class": s.vulnerability_class,
                 "confidence": s.confidence, "hazard": s.hazard, "status": "screening", "missing": s.missing,
                 "factors": s.factors},
        "sources": {"wikidata": f"https://www.wikidata.org/wiki/{o.qid}" if o.qid else None,
                    "osm_license": "ODbL, © участники OpenStreetMap", "osm_retrieved": site.get("retrieved") if site else None},
        "updated_at": o.updated_at,
    }
    if len(_cache) > 500:
        _cache.clear()
    _cache[key] = out
    return out


def summary(a: dict) -> dict:
    return {k: a[k] for k in ("id", "slug", "status", "name_ru", "name_en", "city", "country", "year", "height_m",
                              "structural_system", "overall_confidence", "coords")} | {
        "architects": [x["name"] for x in a["architects"]], "styles": [x["name"] for x in a["styles"]],
        "photo": a["photos"][0] if a["photos"] else None, "risk_tier": a["risk"]["tier"],
        "vulnerability_class": a["risk"]["vulnerability_class"],
        "structural_label": value_label("structural_system", a["structural_system"]) if a["structural_system"] else None,
    }


# ---------------- заполнение и экспорт ----------------
def slugify(text: str) -> str:
    tr = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя", ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "i", "k", "l", "m",
                                                     "n", "o", "p", "r", "s", "t", "u", "f", "h", "c", "ch", "sh", "sch",
                                                     "", "y", "", "e", "yu", "ya"]))
    s = "".join(tr.get(ch, ch) for ch in text.lower())
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:100] or "object"


def get_or_create(db: Session, model, name: str):
    name = name.strip()
    row = db.scalar(select(model).where(model.name == name))
    if not row:
        row = model(name=name)
        db.add(row)
        db.flush()
    return row


def _year_of(t: str | None) -> int | None:
    if not t:
        return None
    try:
        return int(str(t).lstrip("+")[:4])
    except ValueError:
        return None


def object_from_seed(db: Session, d: dict) -> CatalogObject:
    """Создаёт объект каталога из записи objects.json (первичное заполнение базы)."""
    cur = d.get("curated") or {}
    fs = {f: "wikidata" for f in SOURCED_FIELDS} if d.get("qid") else {}
    architects = d.get("architects") or []
    if not architects and "architect" in cur:
        architects = [cur["architect"]["value"]]
        fs["architects"] = "editor"
    styles = d.get("styles") or []
    if not styles and "style" in cur:
        styles = [cur["style"]["value"]]
        fs["styles"] = "editor"
    year = d.get("year") or _year_of(d.get("inception")) or _year_of(d.get("opening"))
    if not year and "opening_year" in cur:
        year = cur["opening_year"]["value"]
        fs["year"] = "editor"
    o = CatalogObject(
        slug=d["slug"], qid=d.get("qid"), status=d.get("status", "published"), name_ru=d["name_ru"],
        name_full_ru=d.get("name_full_ru"), name_en=d.get("name_en"), city=d.get("city"), country=d.get("country"),
        lat=d["coords"]["lat"], lon=d["coords"]["lon"], year=year, height_m=d.get("height_m"), floors=d.get("floors"),
        structural_system=(cur.get("structural_system") or {}).get("value") or d.get("structural_system"),
        structural_note=(cur.get("structural_system") or {}).get("note") or d.get("structural_note"),
        building_type=(cur.get("building_type") or {}).get("value") or d.get("building_type"),
        materials=d.get("materials") or [], heritage=d.get("heritage") or [], instance_of=d.get("instance_of") or [],
        extract_ru=d.get("extract_ru"), wiki_ru=d.get("wiki_ru"), notes=d.get("notes") or [],
        field_sources=d.get("field_sources") or fs,
    )
    db.add(o)  # сначала в сессию: тогда связи с новыми архитекторами и стилями сохраняются без предупреждений
    with db.no_autoflush:
        o.architects = [get_or_create(db, Architect, n) for n in dict.fromkeys(architects)]
        o.styles = [get_or_create(db, Style, n) for n in dict.fromkeys(styles)]
    for i, p in enumerate(d.get("photos") or []):
        o.photos.append(CatalogPhoto(kind="photo", position=i, **{k: p.get(k) for k in
                                                                  ("file", "url", "page", "author", "license", "license_url", "w", "h")}))
    if d.get("plan"):
        p = d["plan"]
        o.photos.append(CatalogPhoto(kind="plan", position=99, **{k: p.get(k) for k in
                                                                  ("file", "url", "page", "author", "license", "license_url", "w", "h")}))
    db.add(o)
    db.flush()
    osm = DATA_DIR / "osm" / f"{d['slug']}.json"
    if osm.exists():
        data = json.loads(osm.read_text(encoding="utf-8"))
        db.add(SitePlan(object_id=o.id, data=data, retrieved=data.get("retrieved"), features=len(data["features"])))
    return o


def seed_catalog(db: Session) -> int:
    if db.scalar(select(CatalogObject.id).limit(1)):
        return 0
    rows = json.loads((DATA_DIR / "objects.json").read_text(encoding="utf-8"))
    for d in rows:
        object_from_seed(db, d)
    db.commit()
    return len(rows)


# Редакционные исправления данных, найденные после первичного заполнения базы.
# seed_catalog наполняет только пустую базу, поэтому исправления применяются отдельно и повторно ничего не меняют.
DATA_FIXES = [
    {   # КТ4: тестировщик спросил ИИ «кто архитектор Байтерека?» и получил «Норман Фостер».
        # Ошибка пришла из Wikidata (Q804210, P84). По ru.wikipedia и книге «В сердце Евразии» (2005, с. 156–161)
        # проект делала группа Союза архитекторов Казахстана под руководством А. Рустембекова.
        "slug": "bayterek", "wrong": "Норман Фостер",
        "architects": ["Акмурза Рустембеков", "Суйерхан Базарбаев", "Жумабек Айтбалаев"],
        "note": "Архитекторы — по русской Википедии: группа Союза архитекторов Казахстана под руководством Акмурзы Рустембекова. "
                "В Wikidata Норман Фостер указан ошибочно — его в Астане проекты «Хан Шатыр» и Дворец мира и согласия.",
    },
    {   # Нашёл детектор аномалий на странице «ИИ»: 1483 м на 88 этажей — 16,9 м на этаж.
        # 1483 — высота в футах (Wikidata отдала значение без перевода единиц), в метрах — 451,9.
        "slug": "petronas-towers", "field": "height_m", "wrong": 1483.0, "value": 451.9,
        "note": "Высота 451,9 м. В исходных данных стояло 1483 — это высота в футах; ошибку нашёл детектор аномалий ИИ.",
    },
    {   # Нынешняя башня замка Осака восстановлена в 1931 г. из железобетона (в 1997 г. — реставрация);
        # деревянная — только отделка. Wikidata ставила «древесину» первой, и ИИ принимал её за главный материал.
        "slug": "osaka-castle", "field": "materials", "wrong": ["древесина", "бетон"], "value": ["железобетон", "древесина"],
        "note": "Главная башня восстановлена в 1931 году из железобетона; дерево — в отделке. Порядок материалов исправлен.",
    },
]

# «Год» из Wikidata (P571) у этих зданий — начало строительства (у Атомиума — ошибка), а на сайте показан как год постройки.
# Берём год завершения или открытия: Wikidata P1619 и P793, Википедия. Старые соборы не трогаем: их строили веками.
DATA_FIXES += [
    {"slug": slug, "field": "year", "wrong": wrong, "value": value, "note": note} for slug, wrong, value, note in (
        ("atomium", 1955, 1958, "Год исправлен с 1955 на 1958: Атомиум открыт к Всемирной выставке 1958 года."),
        ("burj-khalifa", 2004, 2010, "Строительство началось в 2004 году, здание открыто в 2010 году."),
        ("eiffel-tower", 1887, 1889, "Строительство началось в 1887 году, башня открыта в 1889 году."),
        ("willis-tower", 1971, 1973, "Год исправлен с 1971 на 1973 — год открытия небоскрёба."),
        ("petronas-towers", 1993, 1998, "Строительство началось в 1993 году, башни завершены в 1998 году."),
        ("ostankino-tower", 1960, 1967, "Строительство началось в 1960 году, башня открыта в 1967 году."),
        ("solomon-r-guggenheim-museum", 1937, 1959, "Музейный фонд основан в 1937 году, здание Райта открыто в 1959 году."),
    )
]

# Wikidata не отдала материалы (P186) для этих зданий, и ИИ угадывал систему вслепую —
# «Вестминстерское аббатство — дерево». Основные материалы несущих конструкций — по Википедии.
# Заполняем только пустые списки: данные из источников и правки редакторов не трогаем.
MATERIAL_FILLS = {
    "almaty-tv-tower": ["сталь"],
    "atomium": ["сталь", "алюминий"],
    "bayterek": ["сталь", "стекло"],
    "beijing-national-stadium": ["сталь"],
    "bibi-khanym-mosque": ["обожжённый кирпич"],
    "cctv-headquarters": ["сталь", "стекло"],
    "centre-georges-pompidou": ["сталь", "стекло"],
    "cologne-cathedral": ["камень (трахит, песчаник)"],
    "flatiron-building": ["сталь", "известняк", "терракота"],
    "genbaku-dome": ["кирпич", "сталь"],
    "giant-wild-goose-pagoda": ["кирпич"],
    "guggenheim-bilbao": ["сталь", "титан", "известняк", "стекло"],
    "habitat-67": ["сборный железобетон"],
    "hall-of-supreme-harmony": ["древесина"],
    "himeji-castle": ["древесина", "штукатурка", "камень"],
    "hotel-kazakhstan": ["монолитный железобетон"],
    "khan-shatyr-entertainment-center": ["сталь", "ETFE-плёнка"],
    "kiyomizu-dera": ["древесина"],
    "lotus-temple": ["бетон", "мрамор"],
    "matsumoto-castle": ["древесина", "камень"],
    "notre-dame-de-chartres": ["известняк"],
    "palace-of-the-republic-almaty": ["железобетон"],
    "petronas-towers": ["железобетон", "сталь", "стекло"],
    "salk-institute-for-biological-studies": ["бетон"],
    "seagram-building": ["сталь", "бронза", "стекло"],
    "shanghai-tower": ["железобетон", "сталь", "стекло"],
    "solomon-r-guggenheim-museum": ["железобетон"],
    "t-dai-ji-temple": ["древесина"],
    "temple-of-heaven": ["древесина"],
    "tokyo-tower": ["сталь"],
    "twa-flight-center": ["железобетон"],
    "westminster-abbey": ["известняк"],
}


def apply_material_fills(db: Session) -> int:
    rows = db.scalars(select(CatalogObject).where(CatalogObject.slug.in_(list(MATERIAL_FILLS))))
    n = 0
    for o in rows:
        if o.materials:
            continue
        o.materials = list(MATERIAL_FILLS[o.slug])
        o.field_sources = {**(o.field_sources or {}), "materials": "editor"}
        n += 1
    return n


def apply_data_fixes(db: Session) -> int:
    n = apply_material_fills(db)
    for fx in DATA_FIXES:
        o = db.scalar(select(CatalogObject).where(CatalogObject.slug == fx["slug"]))
        if not o:
            continue
        if "field" in fx:  # исправление значения поля
            if getattr(o, fx["field"]) != fx["wrong"]:
                continue
            setattr(o, fx["field"], fx["value"])
            o.field_sources = {**(o.field_sources or {}), fx["field"]: "editor"}
        else:              # исправление архитекторов
            if not any(a.name == fx["wrong"] for a in o.architects):
                continue
            o.architects = [get_or_create(db, Architect, name) for name in fx["architects"]]
            o.field_sources = {**(o.field_sources or {}), "architects": "editor"}
        if fx["note"] not in (o.notes or []):
            o.notes = [*(o.notes or []), fx["note"]]
        n += 1
    if n:
        db.commit()
    return n


def sync_seed_objects(db: Session) -> int:
    """Объекты из objects.json, которых ещё нет в базе (каталог пополнили после первого запуска сайта)."""
    rows = json.loads((DATA_DIR / "objects.json").read_text(encoding="utf-8"))
    have = set(db.scalars(select(CatalogObject.slug)))
    added = [object_from_seed(db, d) for d in rows if d["slug"] not in have]
    if added:
        db.commit()
    return len(added)


def export_object(db: Session, o: CatalogObject) -> dict:
    def ph(p):
        return {k: getattr(p, k) for k in ("file", "url", "page", "author", "license", "license_url", "w", "h")}
    return {
        "slug": o.slug, "qid": o.qid, "status": o.status, "name_ru": o.name_ru, "name_full_ru": o.name_full_ru,
        "name_en": o.name_en, "city": o.city, "country": o.country, "coords": {"lat": o.lat, "lon": o.lon},
        "wiki_ru": o.wiki_ru, "extract_ru": o.extract_ru, "architects": [a.name for a in o.architects],
        "styles": [s.name for s in o.styles], "materials": o.materials, "heritage": o.heritage,
        "instance_of": o.instance_of, "year": o.year, "height_m": o.height_m, "floors": o.floors,
        "structural_system": o.structural_system, "structural_note": o.structural_note,
        "building_type": o.building_type, "notes": o.notes, "field_sources": o.field_sources,
        "photos": [ph(p) for p in o.photos if p.kind == "photo"],
        "plan": next((ph(p) for p in o.photos if p.kind == "plan"), None),
    }


def export_catalog(db: Session, write_files: bool = False) -> list[dict]:
    objs = list(db.scalars(select(CatalogObject).order_by(CatalogObject.id)))
    out = [export_object(db, o) for o in objs]
    if write_files:
        (DATA_DIR / "objects.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        (DATA_DIR / "osm").mkdir(exist_ok=True)
        for o in objs:
            if (site := load_site(db, o)):
                (DATA_DIR / "osm" / f"{o.slug}.json").write_text(json.dumps(site, ensure_ascii=False, separators=(",", ":")),
                                                                 encoding="utf-8")
    return out
