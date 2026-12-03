"""Админка: объекты каталога, фото, генпланы, модерация правок, журнал, сейсмозоны, пользователи, экспорт."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..catalog_models import AuditLog, CatalogObject, CatalogPhoto, SitePlan, Suggestion
from ..catalog_service import (EDITABLE_FIELDS, SOURCED_FIELDS, analyze, export_catalog, get_or_create,
                               object_from_seed, slugify, summary)
from ..catalog_models import Architect, Style
from ..deps import DB, CurrentUser, audit, need
from ..models import SeismicZone, User, now
from ..osm_site import fetch as fetch_osm
from ..vocab import BUILDING_TYPES, ROLE_LABELS, STRUCTURAL_SYSTEMS

router = APIRouter(prefix="/api/admin")


def _obj(db, oid: int) -> CatalogObject:
    o = db.get(CatalogObject, oid)
    if not o:
        raise HTTPException(404, "Объект не найден")
    return o


def apply_changes(db, o: CatalogObject, changes: dict, user: User, source: str = "editor") -> list[str]:
    """Применяет правки к объекту, проверяя значения. Поля с доказательной силой помечаются как «editor»."""
    done = []
    fs = dict(o.field_sources or {})
    for field, value in changes.items():
        if field not in EDITABLE_FIELDS:
            raise HTTPException(422, f"Поле {field} нельзя изменить")
        if field in ("architects", "styles"):
            names = [v.strip() for v in (value if isinstance(value, list) else str(value).split(",")) if str(v).strip()]
            model = Architect if field == "architects" else Style
            setattr(o, field, [get_or_create(db, model, n) for n in dict.fromkeys(names)])
        elif field in ("materials", "heritage", "notes"):
            vals = value if isinstance(value, list) else [v.strip() for v in str(value).split(";" if field == "notes" else ",")]
            setattr(o, field, [v for v in vals if v])
        elif field in ("year", "floors"):
            setattr(o, field, int(float(value)) if value not in (None, "") else None)
        elif field in ("height_m", "lat", "lon"):
            if value in (None, "") and field in ("lat", "lon"):
                raise HTTPException(422, "Координаты обязательны")
            v = float(value) if value not in (None, "") else None
            if field == "lat" and v is not None and not -90 <= v <= 90 or field == "lon" and v is not None and not -180 <= v <= 180:
                raise HTTPException(422, "Координаты вне диапазона")
            setattr(o, field, v)
        elif field == "structural_system":
            if value and value not in STRUCTURAL_SYSTEMS:
                raise HTTPException(422, "Неизвестная несущая система")
            o.structural_system = value or None
        elif field == "building_type":
            if value and value not in BUILDING_TYPES:
                raise HTTPException(422, "Неизвестный тип здания")
            o.building_type = value or None
        else:
            setattr(o, field, (str(value).strip() or None) if value is not None else None)
        if field in SOURCED_FIELDS:
            fs[field] = source
        done.append(field)
    o.field_sources = fs
    o.updated_at = now()
    return done


# ---------------- объекты ----------------
class ObjectIn(BaseModel):
    """Создание объекта (вручную или из импорта Wikidata, формат как в objects.json)."""
    slug: str | None = None
    qid: str | None = None
    status: str = "draft"
    name_ru: str = Field(min_length=1, max_length=255)
    name_full_ru: str | None = None
    name_en: str | None = None
    city: str | None = None
    country: str | None = None
    coords: dict
    wiki_ru: str | None = None
    extract_ru: str | None = None
    architects: list[str] = []
    styles: list[str] = []
    materials: list[str] = []
    heritage: list[str] = []
    instance_of: list[str] = []
    year: int | None = None
    height_m: float | None = None
    floors: int | None = None
    structural_system: str | None = None
    structural_note: str | None = None
    building_type: str | None = None
    notes: list[str] = []
    photos: list[dict] = []
    plan: dict | None = None
    field_sources: dict | None = None
    fetch_site_plan: bool = True


@router.get("/objects")
def list_objects(db: DB, user: CurrentUser):
    need(user, "catalog_edit")
    rows = db.scalars(select(CatalogObject).order_by(CatalogObject.updated_at.desc()))
    pending = dict(db.execute(select(Suggestion.object_id, func.count()).where(Suggestion.status == "pending")
                              .group_by(Suggestion.object_id)).all())
    out = []
    for o in rows:
        sp = db.get(SitePlan, o.id)
        out.append({"id": o.id, "slug": o.slug, "name_ru": o.name_ru, "city": o.city, "country": o.country, "year": o.year,
                    "status": o.status, "qid": o.qid, "structural_system": o.structural_system,
                    "photos": sum(1 for p in o.photos if p.kind == "photo"), "has_plan": any(p.kind == "plan" for p in o.photos),
                    "site_features": sp.features if sp else 0, "pending_suggestions": pending.get(o.id, 0),
                    "updated_at": o.updated_at, "photo": next((p.url for p in o.photos if p.kind == "photo"), None)})
    return out


@router.get("/objects/{oid}")
def get_object(oid: int, db: DB, user: CurrentUser):
    need(user, "catalog_edit")
    o = _obj(db, oid)
    return {"id": o.id, "slug": o.slug, "qid": o.qid, "status": o.status, "name_ru": o.name_ru,
            "name_full_ru": o.name_full_ru, "name_en": o.name_en, "city": o.city, "country": o.country,
            "lat": o.lat, "lon": o.lon, "year": o.year, "height_m": o.height_m, "floors": o.floors,
            "structural_system": o.structural_system, "structural_note": o.structural_note,
            "building_type": o.building_type, "materials": o.materials, "heritage": o.heritage, "notes": o.notes,
            "extract_ru": o.extract_ru, "wiki_ru": o.wiki_ru, "field_sources": o.field_sources,
            "architects": [a.name for a in o.architects], "styles": [s.name for s in o.styles],
            "photos": [{"id": p.id, "kind": p.kind, "url": p.url, "page": p.page, "author": p.author,
                        "license": p.license, "position": p.position} for p in o.photos],
            "site": {"features": (db.get(SitePlan, o.id) or SitePlan(features=0)).features,
                     "retrieved": (db.get(SitePlan, o.id) or SitePlan()).retrieved}}


@router.post("/objects")
def create_object(body: ObjectIn, db: DB, user: CurrentUser):
    need(user, "catalog_edit")
    if body.qid and db.scalar(select(CatalogObject.id).where(CatalogObject.qid == body.qid)):
        raise HTTPException(409, f"Объект {body.qid} уже есть в каталоге")
    if body.structural_system and body.structural_system not in STRUCTURAL_SYSTEMS:
        raise HTTPException(422, "Неизвестная несущая система")
    lat, lon = body.coords.get("lat"), body.coords.get("lon")
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HTTPException(422, "Нужны корректные координаты")
    slug = base = slugify(body.slug or body.name_en or body.name_ru)
    i = 2
    while db.scalar(select(CatalogObject.id).where(CatalogObject.slug == slug)):
        slug, i = f"{base}-{i}", i + 1
    data = body.model_dump() | {"slug": slug, "status": body.status if body.status in ("draft", "published") else "draft"}
    if not body.field_sources:
        data["field_sources"] = {f: ("wikidata" if body.qid else "editor") for f in SOURCED_FIELDS}
        for f in ("structural_system", "building_type"):
            data["field_sources"][f] = "editor"
    o = object_from_seed(db, data)
    o.created_by = user.id
    site_msg = None
    if body.fetch_site_plan:
        try:
            site = fetch_osm(o.lat, o.lon)
            db.add(SitePlan(object_id=o.id, data=site, retrieved=site["retrieved"], features=len(site["features"])))
            site_msg = f"генплан: {len(site['features'])} объектов OSM"
        except Exception as e:  # noqa: BLE001 — генплан не обязателен для создания объекта
            site_msg = f"генплан не загружен: {e.__class__.__name__}"
    audit(db, user, "create", "catalog_object", o.id, name=o.name_ru, qid=o.qid, site=site_msg)
    db.commit()
    return {"id": o.id, "slug": o.slug, "site": site_msg}


class ObjectPatch(BaseModel):
    changes: dict


@router.put("/objects/{oid}")
def update_object(oid: int, body: ObjectPatch, db: DB, user: CurrentUser):
    need(user, "catalog_edit")
    o = _obj(db, oid)
    fields = apply_changes(db, o, body.changes, user)
    audit(db, user, "update", "catalog_object", o.id, fields=fields)
    db.commit()
    return {"ok": True, "fields": fields}


@router.post("/objects/{oid}/status/{status}")
def set_status(oid: int, status: str, db: DB, user: CurrentUser):
    need(user, "catalog_edit")
    if status not in ("draft", "published"):
        raise HTTPException(422, "Статус: draft или published")
    o = _obj(db, oid)
    o.status, o.updated_at = status, now()
    audit(db, user, "publish" if status == "published" else "unpublish", "catalog_object", o.id)
    db.commit()
    return {"status": o.status}


@router.delete("/objects/{oid}", status_code=204)
def delete_object(oid: int, db: DB, user: CurrentUser):
    need(user, "catalog_edit")
    o = _obj(db, oid)
    audit(db, user, "delete", "catalog_object", o.id, name=o.name_ru, slug=o.slug)
    db.delete(o)
    db.commit()
    return Response(status_code=204)


@router.post("/objects/{oid}/site-plan")
def refresh_site(oid: int, db: DB, user: CurrentUser):
    need(user, "catalog_edit")
    o = _obj(db, oid)
    try:
        site = fetch_osm(o.lat, o.lon)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"OpenStreetMap не ответил: {e.__class__.__name__}")
    sp = db.get(SitePlan, o.id) or SitePlan(object_id=o.id)
    sp.data, sp.retrieved, sp.features = site, site["retrieved"], len(site["features"])
    db.merge(sp)
    o.updated_at = now()
    audit(db, user, "site_plan", "catalog_object", o.id, features=sp.features)
    db.commit()
    return {"features": sp.features, "retrieved": sp.retrieved}


class PhotoIn(BaseModel):
    kind: str = "photo"
    url: str = Field(min_length=8, max_length=800)
    page: str | None = None
    file: str | None = None
    author: str | None = None
    license: str | None = None
    license_url: str | None = None
    w: int | None = None
    h: int | None = None


@router.post("/objects/{oid}/photos")
def add_photo(oid: int, body: PhotoIn, db: DB, user: CurrentUser):
    need(user, "catalog_edit")
    o = _obj(db, oid)
    if not body.url.startswith("https://"):
        raise HTTPException(422, "Ссылка на фото должна начинаться с https://")
    if body.kind == "plan":
        o.photos = [p for p in o.photos if p.kind != "plan"]
    pos = 99 if body.kind == "plan" else max([p.position for p in o.photos if p.kind == "photo"] or [-1]) + 1
    o.photos.append(CatalogPhoto(position=pos, **body.model_dump()))
    o.updated_at = now()
    audit(db, user, "add_photo", "catalog_object", o.id, kind=body.kind, url=body.url)
    db.commit()
    return {"ok": True}


@router.post("/photos/{pid}/main")
def make_main(pid: int, db: DB, user: CurrentUser):
    need(user, "catalog_edit")
    p = db.get(CatalogPhoto, pid)
    if not p or p.kind != "photo":
        raise HTTPException(404, "Фото не найдено")
    o = _obj(db, p.object_id)
    photos = sorted((x for x in o.photos if x.kind == "photo"), key=lambda x: (x.id != pid, x.position))
    for i, x in enumerate(photos):
        x.position = i
    o.updated_at = now()
    audit(db, user, "main_photo", "catalog_object", o.id, photo=pid)
    db.commit()
    return {"ok": True}


@router.delete("/photos/{pid}", status_code=204)
def delete_photo(pid: int, db: DB, user: CurrentUser):
    need(user, "catalog_edit")
    p = db.get(CatalogPhoto, pid)
    if not p:
        raise HTTPException(404, "Фото не найдено")
    o = _obj(db, p.object_id)
    o.updated_at = now()
    audit(db, user, "delete_photo", "catalog_object", o.id, url=p.url)
    db.delete(p)
    db.commit()
    return Response(status_code=204)


# ---------------- модерация ----------------
@router.get("/suggestions")
def suggestions(db: DB, user: CurrentUser, status: str = "pending"):
    need(user, "moderate")
    rows = db.scalars(select(Suggestion).where(Suggestion.status == status).order_by(Suggestion.id.desc()))
    out = []
    for s in rows:
        author = db.get(User, s.user_id)
        current = getattr(s.object, s.field, None)
        if s.field in ("architects", "styles"):
            current = [x.name for x in current]
        out.append({"id": s.id, "object_id": s.object_id, "slug": s.object.slug, "object": s.object.name_ru,
                    "field": s.field, "value": s.value, "current": current, "comment": s.comment, "status": s.status,
                    "author": author.name if author else "—", "author_role": ROLE_LABELS.get(author.global_role) if author else "",
                    "created_at": s.created_at, "review_comment": s.review_comment})
    return out


class ReviewIn(BaseModel):
    comment: str = Field("", max_length=1000)


@router.post("/suggestions/{sid}/{decision}")
def review(sid: int, decision: str, body: ReviewIn, db: DB, user: CurrentUser):
    need(user, "moderate")
    s = db.get(Suggestion, sid)
    if not s or s.status != "pending":
        raise HTTPException(404, "Предложение не найдено или уже рассмотрено")
    if decision not in ("approve", "reject"):
        raise HTTPException(422, "approve или reject")
    if decision == "approve":
        apply_changes(db, s.object, {s.field: s.value}, user)
    s.status = "approved" if decision == "approve" else "rejected"
    s.reviewed_by, s.reviewed_at, s.review_comment = user.id, now(), body.comment
    audit(db, user, s.status, "suggestion", s.id, object=s.object_id, field=s.field)
    db.commit()
    return {"status": s.status}


# ---------------- журнал ----------------
@router.get("/audit")
def audit_log(db: DB, user: CurrentUser, limit: int = 100):
    need(user, "moderate")
    names = {u.id: u.name for u in db.scalars(select(User))}
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 500)))
    return [{"id": r.id, "actor": names.get(r.actor_id, "система"), "action": r.action, "entity": r.entity,
             "entity_id": r.entity_id, "payload": r.payload, "at": r.at} for r in rows]


# ---------------- сейсмозоны ----------------
class ZoneIn(BaseModel):
    place: str = Field(min_length=1, max_length=128)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    radius_km: float = Field(gt=0, le=500)
    intensity: int = Field(ge=5, le=12)
    source_code: str = Field("editor", max_length=64)
    note: str = Field("", max_length=500)


@router.post("/zones")
def add_zone(body: ZoneIn, db: DB, user: CurrentUser):
    need(user, "zones_edit")
    official = body.source_code not in ("demo", "editor")
    z = SeismicZone(**body.model_dump(), reliability=0.9 if official else 0.5)
    db.add(z)
    db.flush()
    audit(db, user, "create", "seismic_zone", z.id, place=z.place, intensity=z.intensity)
    db.commit()
    return {"id": z.id}


@router.delete("/zones/{zid}", status_code=204)
def delete_zone(zid: int, db: DB, user: CurrentUser):
    need(user, "zones_edit")
    z = db.get(SeismicZone, zid)
    if not z:
        raise HTTPException(404, "Зона не найдена")
    audit(db, user, "delete", "seismic_zone", z.id, place=z.place)
    db.delete(z)
    db.commit()
    return Response(status_code=204)


# ---------------- пользователи ----------------
@router.get("/users")
def users(db: DB, user: CurrentUser):
    need(user, "users_manage")
    return [{"id": u.id, "email": u.email, "name": u.name, "role": u.global_role, "role_label": ROLE_LABELS[u.global_role],
             "created_at": u.created_at} for u in db.scalars(select(User).order_by(User.id))]


class RoleIn(BaseModel):
    role: str


@router.put("/users/{uid}/role")
def set_role(uid: int, body: RoleIn, db: DB, user: CurrentUser):
    need(user, "users_manage")
    if body.role not in ROLE_LABELS:
        raise HTTPException(422, "Неизвестная роль")
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "Пользователь не найден")
    if u.id == user.id and body.role != "admin":
        raise HTTPException(409, "Нельзя снять с себя роль администратора")
    old, u.global_role = u.global_role, body.role
    audit(db, user, "set_role", "user", u.id, old=old, new=body.role)
    db.commit()
    return {"ok": True}


# ---------------- экспорт ----------------
@router.get("/export.json")
def export_json(db: DB, user: CurrentUser):
    need(user, "catalog_edit")
    return export_catalog(db)


@router.get("/overview")
def overview(db: DB, user: CurrentUser):
    need(user, "catalog_edit")
    objs = list(db.scalars(select(CatalogObject)))
    return {
        "objects": len(objs), "published": sum(o.status == "published" for o in objs),
        "drafts": sum(o.status == "draft" for o in objs),
        "without_structure": sum(o.structural_system is None for o in objs),
        "without_photo": sum(not any(p.kind == "photo" for p in o.photos) for o in objs),
        "pending_suggestions": db.scalar(select(func.count()).select_from(Suggestion).where(Suggestion.status == "pending")),
        "users": db.scalar(select(func.count()).select_from(User)),
        "zones": db.scalar(select(func.count()).select_from(SeismicZone)),
        "recent": [summary(analyze(db, o)) for o in sorted(objs, key=lambda o: o.updated_at, reverse=True)[:5]],
    }
