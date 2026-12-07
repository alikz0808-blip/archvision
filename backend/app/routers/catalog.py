"""Публичный каталог: поиск и фильтры, страница объекта, карта, лента времени, сравнение, статистика, экспорт;
коллекции пользователей и предложения правок."""
from __future__ import annotations

import csv
import io
import time
from collections import Counter

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import event, select
from sqlalchemy.orm import Session, selectinload

from .. import ask as ask_ai
from .. import ml
from .. import photo_cache
from ..catalog_models import Architect, CatalogObject, Collection, CollectionItem, MLModel, Style, Suggestion
from ..catalog_service import EDITABLE_FIELDS, analyze, load_site, prefetch_for_list, summary
from ..deps import DB, CurrentUser, OptionalUser, audit, need
from ..ml_service import prediction_for_object
from ..models import SeismicZone
from ..security import can
from ..vocab import BUILDING_TYPES, STRUCTURAL_SYSTEMS

router = APIRouter(prefix="/api")

ERAS = [("ancient", "Античность (до 500)", -10_000, 499), ("medieval", "Средние века (500–1499)", 500, 1499),
        ("early_modern", "Новое время (1500–1799)", 1500, 1799), ("c19", "XIX век", 1800, 1899),
        ("c20", "XX век", 1900, 1999), ("c21", "XXI век", 2000, 10_000)]


def era_of(year: int | None) -> str | None:
    if year is None:
        return None
    return next((k for k, _, a, b in ERAS if a <= year <= b), None)


def _visible(db, user) -> list[CatalogObject]:
    q = select(CatalogObject).order_by(CatalogObject.name_ru).options(
        selectinload(CatalogObject.photos), selectinload(CatalogObject.architects), selectinload(CatalogObject.styles))
    if not can(user, "catalog_edit"):
        q = q.where(CatalogObject.status == "published")
    objects = list(db.scalars(q))
    prefetch_for_list(db, objects)
    return objects


# Готовые разборы для списков (каталог, карта, лента, статистика). Пересчёт 52 разборов на бесплатном
# сервере занимает секунды, поэтому держим результат в памяти и сбрасываем при любой записи в каталог,
# сейсмозоны или модели (см. _forget_lists). Ключ — видит ли пользователь черновики.
_LIST_TTL = 600.0
_lists: dict[bool, tuple[float, list[dict]]] = {}
_WATCHED = (CatalogObject, Architect, Style, SeismicZone, MLModel)


@event.listens_for(Session, "before_flush")
def _forget_lists(session, _ctx, _instances) -> None:
    if any(isinstance(x, _WATCHED) or type(x).__module__.endswith("catalog_models")
           for x in (*session.new, *session.dirty, *session.deleted)):
        _lists.clear()


def _analyses(db, user) -> list[dict]:
    editor = can(user, "catalog_edit")
    hit = _lists.get(editor)
    if hit and time.monotonic() - hit[0] < _LIST_TTL:
        return hit[1]
    out = []
    for o in _visible(db, user):
        a = analyze(db, o, prediction_for_object(db, o))
        a["era"] = era_of(a["year"])
        a["group"] = ml.SYSTEM_TO_GROUP.get(a["structural_system"] or "")
        out.append(a)
    _lists[editor] = (time.monotonic(), out)
    return out


def _filter(items: list[dict], q=None, style=None, architect=None, country=None, structure=None, vclass=None,
            era=None, tier=None) -> list[dict]:
    def ok(a):
        if q:
            hay = " ".join([a["name_ru"], a["name_en"] or "", a["city"] or "", a["country"] or "",
                            *[x["name"] for x in a["architects"]], *[x["name"] for x in a["styles"]]]).lower()
            if q.lower() not in hay:
                return False
        if style and not any(s["id"] == style for s in a["styles"]):
            return False
        if architect and not any(x["id"] == architect for x in a["architects"]):
            return False
        if country and a["country"] != country:
            return False
        if structure and structure not in (a["group"], a["structural_system"]):
            return False
        if vclass and a["risk"]["vulnerability_class"] != vclass:
            return False
        if era and a["era"] != era:
            return False
        if tier and a["risk"]["tier"] != tier:
            return False
        return True
    return [a for a in items if ok(a)]


SORTS = {"name": lambda a: a["name_ru"], "year": lambda a: (a["year"] is None, a["year"] or 0),
         "-year": lambda a: (a["year"] is None, -(a["year"] or 0)), "-height": lambda a: -(a["height_m"] or 0),
         "-confidence": lambda a: -a["overall_confidence"]}


@router.get("/catalog")
def catalog(db: DB, user: OptionalUser, q: str | None = None, style: int | None = None, architect: int | None = None,
            country: str | None = None, structure: str | None = None, vclass: str | None = None,
            era: str | None = None, tier: str | None = None, sort: str = "name"):
    all_items = _analyses(db, user)
    items = _filter(all_items, q, style, architect, country, structure, vclass, era, tier)
    items.sort(key=SORTS.get(sort, SORTS["name"]))
    facets = {
        "countries": Counter(a["country"] for a in all_items if a["country"]).most_common(),
        "structures": [(g, ml.GROUPS[g], sum(1 for a in all_items if a["group"] == g)) for g in ml.GROUPS],
        "eras": [(k, label, sum(1 for a in all_items if a["era"] == k)) for k, label, _, _ in ERAS],
        "vclasses": sorted(Counter(a["risk"]["vulnerability_class"] for a in all_items if a["risk"]["vulnerability_class"]).items()),
        "styles": sorted({(s["id"], s["name"]) for a in all_items for s in a["styles"]}, key=lambda t: t[1]),
        "architects": sorted({(x["id"], x["name"]) for a in all_items for x in a["architects"]}, key=lambda t: t[1]),
    }
    return {"total": len(all_items), "count": len(items), "items": [summary(a) | {"era": a["era"]} for a in items],
            "facets": facets}


@router.get("/catalog/export.csv")
def catalog_csv(db: DB, user: OptionalUser, q: str | None = None, style: int | None = None, architect: int | None = None,
                country: str | None = None, structure: str | None = None, vclass: str | None = None,
                era: str | None = None, tier: str | None = None):
    items = _filter(_analyses(db, user), q, style, architect, country, structure, vclass, era, tier)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["slug", "Название", "Город", "Страна", "Год", "Архитекторы", "Стили", "Несущая система", "Высота, м",
                "Этажей", "Класс EMS-98", "Класс скрининга", "Достоверность", "Широта", "Долгота", "Wikidata"])
    for a in items:
        w.writerow([a["slug"], a["name_ru"], a["city"], a["country"], a["year"], ", ".join(x["name"] for x in a["architects"]),
                    ", ".join(x["name"] for x in a["styles"]), STRUCTURAL_SYSTEMS.get(a["structural_system"] or "", ""),
                    a["height_m"] or "", a["floors"] or "", a["risk"]["vulnerability_class"] or "", a["risk"]["tier_label"],
                    a["overall_confidence"], a["coords"]["lat"], a["coords"]["lon"], a["qid"] or ""])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="archvision-catalog.csv"'})


@router.get("/catalog/map")
def catalog_map(db: DB, user: OptionalUser):
    return [{"slug": a["slug"], "name_ru": a["name_ru"], "city": a["city"], "year": a["year"], **a["coords"],
             "tier": a["risk"]["tier"], "group": a["group"], "photo": a["photos"][0]["url"] if a["photos"] else None}
            for a in _analyses(db, user)]


@router.get("/catalog/timeline")
def catalog_timeline(db: DB, user: OptionalUser):
    items = [a for a in _analyses(db, user) if a["year"] is not None]
    items.sort(key=lambda a: a["year"])
    return [{"slug": a["slug"], "name_ru": a["name_ru"], "year": a["year"], "city": a["city"], "country": a["country"],
             "era": a["era"], "group": a["group"], "architects": [x["name"] for x in a["architects"]],
             "photo": a["photos"][0]["url"] if a["photos"] else None} for a in items]


@router.get("/catalog/stats")
def catalog_stats(db: DB, user: OptionalUser):
    items = _analyses(db, user)
    claims = [c for a in items for c in a["claims"]]
    arch = Counter(x["name"] for a in items for x in a["architects"])
    return {
        "objects": len(items), "claims": len(claims),
        "facts_share": round(sum(c["status"] in ("fact", "verified") for c in claims) / max(1, len(claims)), 3),
        "avg_confidence": round(sum(a["overall_confidence"] for a in items) / max(1, len(items)), 3),
        "by_structure": [(ml.GROUPS[g], sum(1 for a in items if a["group"] == g)) for g in ml.GROUPS],
        "by_era": [(label, sum(1 for a in items if a["era"] == k)) for k, label, _, _ in ERAS],
        "by_country": Counter(a["country"] for a in items if a["country"]).most_common(10),
        "by_vclass": sorted(Counter(a["risk"]["vulnerability_class"] or "—" for a in items).items()),
        "by_tier": Counter(a["risk"]["tier_label"] for a in items).most_common(),
        "by_source": Counter(e["source_title"] for c in claims for e in c["evidence"]).most_common(),
        "top_architects": arch.most_common(8),
        "tallest": sorted(({"slug": a["slug"], "name": a["name_ru"], "height": a["height_m"]} for a in items if a["height_m"]),
                          key=lambda t: -t["height"])[:8],
    }


@router.get("/compare")
def compare(db: DB, user: OptionalUser, slugs: str = Query(..., description="через запятую, 2–4 объекта")):
    names = [s for s in slugs.split(",") if s][:4]
    out = []
    for s in names:
        o = db.scalar(select(CatalogObject).where(CatalogObject.slug == s))
        if not o or (o.status != "published" and not can(user, "catalog_edit")):
            raise HTTPException(404, f"Объект {s} не найден")
        a = analyze(db, o, prediction_for_object(db, o))
        out.append(summary(a) | {"floors": a["floors"], "footprint": a["footprint"], "risk": a["risk"],
                                 "claims_total": len(a["claims"]),
                                 "facts": sum(c["status"] in ("fact", "verified") for c in a["claims"]),
                                 "materials": a["materials"], "building_type": BUILDING_TYPES.get(a["building_type"] or "", None)})
    return out


@router.get("/catalog/{slug}")
def catalog_item(slug: str, db: DB, user: OptionalUser):
    o = db.scalar(select(CatalogObject).where(CatalogObject.slug == slug))
    if not o or (o.status != "published" and not can(user, "catalog_edit")):
        raise HTTPException(404, "Объект не найден")
    pred = prediction_for_object(db, o)
    a = dict(analyze(db, o, pred))
    a["era"] = era_of(a["year"])
    if pred:
        sims = []
        for s in pred.get("similar", []):
            so = db.scalar(select(CatalogObject).where(CatalogObject.slug == s["slug"]))
            if so and so.status == "published":
                sims.append({**s, "name_ru": so.name_ru, "city": so.city, "year": so.year,
                             "photo": next((p.url for p in so.photos if p.kind == "photo"), None)})
        a["ml"] = {k: v for k, v in pred.items() if k != "similar"}
        a["similar"] = sims
    a["can_edit"] = can(user, "catalog_edit")
    return a


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=600)
    history: list[dict] = Field(default_factory=list, max_length=20)


_ask_hits: dict[str, list[float]] = {}


def _ask_limit(key: str, per_min: int = 12) -> None:
    import time
    now = time.time()
    hits = [t for t in _ask_hits.get(key, []) if now - t < 60]
    if len(hits) >= per_min:
        raise HTTPException(429, "Слишком много вопросов подряд — подождите минуту")
    hits.append(now)
    _ask_hits[key] = hits
    if len(_ask_hits) > 5000:
        _ask_hits.clear()


@router.get("/catalog/{slug}/ask")
def ask_info(slug: str):
    return {"mode": "claude" if ask_ai.claude_available() else "local", "suggestions": ask_ai.SUGGESTIONS}


@router.post("/catalog/{slug}/ask")
def ask(slug: str, body: AskIn, request: Request, db: DB, user: OptionalUser):
    """Вопрос ИИ о здании: ответ опирается на разбор объекта (источники, модель, скрининг)."""
    _ask_limit(f"u{user.id}" if user else (request.client.host if request.client else "anon"))
    a = catalog_item(slug, db, user)
    o = db.scalar(select(CatalogObject).where(CatalogObject.slug == slug))
    a = {**a, "structural_note": o.structural_note, "heritage": o.heritage or []}
    return ask_ai.answer(a, body.question, body.history)


@router.get("/img/wm")
def wikimedia_photo(db: DB, u: str = Query(..., max_length=800), w: int = 500):
    """Фото Wikimedia Commons с нашего сервера (кеш в базе). Ширины: 330, 500, 960, 1280, 1920 или 0 — оригинал."""
    try:
        got = photo_cache.get(db, u, w, tries=1)  # в запросе страницы не ждём долго
    except photo_cache.PhotoError as e:
        if e.status in (429, 502):  # Wikimedia занята — пусть браузер попробует напрямую, копию докачает фон
            return RedirectResponse(photo_cache.direct_url(u, w), status_code=302, headers={"Cache-Control": "no-store"})
        raise HTTPException(e.status, str(e))
    if got is None:  # офлайн-режим и копии нет
        return RedirectResponse(photo_cache.direct_url(u, w), status_code=302, headers={"Cache-Control": "no-store"})
    data, ctype = got
    return Response(data, media_type=ctype, headers={"Cache-Control": "public, max-age=2592000, immutable"})


@router.get("/catalog/{slug}/site")
def catalog_site(slug: str, db: DB):
    o = db.scalar(select(CatalogObject).where(CatalogObject.slug == slug))
    site = load_site(db, o) if o else None
    if not site:
        raise HTTPException(404, "Генплан не найден")
    return site


@router.get("/catalog/{slug}/report.pdf")
def catalog_pdf(slug: str, db: DB, user: OptionalUser):
    from ..report import catalog_pdf as make_pdf
    o = db.scalar(select(CatalogObject).where(CatalogObject.slug == slug))
    if not o or o.status != "published":
        raise HTTPException(404, "Объект не найден")
    a = analyze(db, o, prediction_for_object(db, o))
    return Response(make_pdf(a), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="archvision-{slug}.pdf"'})


# ---------------- справочники ----------------
@router.get("/architects")
def architects(db: DB):
    rows = db.scalars(select(Architect).order_by(Architect.name))
    return [{"id": a.id, "name": a.name, "count": sum(1 for o in a.objects if o.status == "published")} for a in rows]


@router.get("/styles")
def styles(db: DB):
    rows = db.scalars(select(Style).order_by(Style.name))
    return [{"id": s.id, "name": s.name, "count": sum(1 for o in s.objects if o.status == "published")} for s in rows]


@router.get("/zones")
def zones(db: DB):
    return [{"id": z.id, "place": z.place, "lat": z.lat, "lon": z.lon, "radius_km": z.radius_km, "intensity": z.intensity,
             "source_code": z.source_code, "reliability": z.reliability, "note": z.note}
            for z in db.scalars(select(SeismicZone).order_by(SeismicZone.place))]


@router.get("/meta/vocab")
def vocab():
    return {"structural_systems": STRUCTURAL_SYSTEMS, "building_types": BUILDING_TYPES, "groups": ml.GROUPS,
            "eras": [(k, label) for k, label, _, _ in ERAS], "editable_fields": sorted(EDITABLE_FIELDS)}


# ---------------- предложения правок ----------------
class SuggestionIn(BaseModel):
    field: str
    value: str | int | float | list[str]
    comment: str = Field("", max_length=1000)


@router.post("/catalog/{slug}/suggestions")
def suggest(slug: str, body: SuggestionIn, db: DB, user: CurrentUser):
    need(user, "suggest")
    o = db.scalar(select(CatalogObject).where(CatalogObject.slug == slug))
    if not o:
        raise HTTPException(404, "Объект не найден")
    if body.field not in EDITABLE_FIELDS:
        raise HTTPException(422, "Это поле нельзя предложить к изменению")
    s = Suggestion(object_id=o.id, user_id=user.id, field=body.field, value=body.value, comment=body.comment.strip())
    db.add(s)
    db.flush()
    audit(db, user, "suggest", "catalog_object", o.id, field=body.field, suggestion=s.id)
    db.commit()
    return {"id": s.id, "status": s.status}


@router.get("/me/suggestions")
def my_suggestions(db: DB, user: CurrentUser):
    rows = db.scalars(select(Suggestion).where(Suggestion.user_id == user.id).order_by(Suggestion.id.desc()))
    return [{"id": s.id, "object": s.object.name_ru, "slug": s.object.slug, "field": s.field, "value": s.value,
             "status": s.status, "review_comment": s.review_comment, "created_at": s.created_at} for s in rows]


# ---------------- коллекции ----------------
class CollectionIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field("", max_length=2000)
    is_public: bool = False


def _collection_out(c: Collection, with_items=True) -> dict:
    d = {"id": c.id, "title": c.title, "description": c.description, "is_public": c.is_public,
         "count": len(c.items), "created_at": c.created_at, "user_id": c.user_id}
    if with_items:
        d["items"] = [{"slug": i.object.slug, "name_ru": i.object.name_ru, "city": i.object.city, "year": i.object.year,
                       "note": i.note, "photo": next((p.url for p in i.object.photos if p.kind == "photo"), None)}
                      for i in c.items]
    return d


def _own_collection(db, user, cid) -> Collection:
    c = db.get(Collection, cid)
    if not c or c.user_id != user.id:
        raise HTTPException(404, "Коллекция не найдена")
    return c


@router.get("/collections")
def my_collections(db: DB, user: CurrentUser):
    return [_collection_out(c, False) | {"slugs": [i.object.slug for i in c.items]}
            for c in db.scalars(select(Collection).where(Collection.user_id == user.id).order_by(Collection.id))]


@router.post("/collections")
def create_collection(body: CollectionIn, db: DB, user: CurrentUser):
    need(user, "collections")
    c = Collection(user_id=user.id, title=body.title.strip(), description=body.description, is_public=body.is_public)
    db.add(c)
    db.commit()
    return _collection_out(c)


@router.get("/collections/{cid}")
def get_collection(cid: int, db: DB, user: OptionalUser):
    c = db.get(Collection, cid)
    if not c or not (c.is_public or (user and c.user_id == user.id)):
        raise HTTPException(404, "Коллекция не найдена")
    return _collection_out(c)


@router.put("/collections/{cid}")
def update_collection(cid: int, body: CollectionIn, db: DB, user: CurrentUser):
    c = _own_collection(db, user, cid)
    c.title, c.description, c.is_public = body.title.strip(), body.description, body.is_public
    db.commit()
    return _collection_out(c)


@router.delete("/collections/{cid}", status_code=204)
def delete_collection(cid: int, db: DB, user: CurrentUser):
    db.delete(_own_collection(db, user, cid))
    db.commit()
    return Response(status_code=204)


class ItemIn(BaseModel):
    note: str = Field("", max_length=500)


@router.put("/collections/{cid}/items/{slug}")
def add_item(cid: int, slug: str, db: DB, user: CurrentUser, body: ItemIn | None = None):
    c = _own_collection(db, user, cid)
    o = db.scalar(select(CatalogObject).where(CatalogObject.slug == slug))
    if not o:
        raise HTTPException(404, "Объект не найден")
    if not any(i.object_id == o.id for i in c.items):
        c.items.append(CollectionItem(object_id=o.id, note=(body.note if body else "")))
        db.commit()
    return _collection_out(c)


@router.delete("/collections/{cid}/items/{slug}")
def remove_item(cid: int, slug: str, db: DB, user: CurrentUser):
    c = _own_collection(db, user, cid)
    c.items = [i for i in c.items if i.object.slug != slug]
    db.commit()
    return _collection_out(c)
