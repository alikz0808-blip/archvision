"""Оценка здания по точке на карте и последние проверенные здания."""
from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..assess import AssessError, assess_site, reverse_address
from ..catalog_models import BuildingAssessment
from ..config import settings
from ..deps import DB, OptionalUser
from ..osm_site import fetch

router = APIRouter(prefix="/api")
_cache: dict = {}
_site_cache: dict = {}  # контуры OSM вокруг точки: при уточнении данных заново не скачиваем
CACHE_S = 600


class Overrides(BaseModel):
    levels: int | None = Field(None, ge=1, le=200)
    year: int | None = Field(None, ge=1000, le=2100)
    material: str | None = Field(None, pattern="^(brick|concrete|reinforced_concrete|panel|stone|wood|steel|adobe|glass)$")
    height: float | None = Field(None, gt=0, le=1000)


class PointIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    overrides: Overrides | None = None


def save_assessment(db, res: dict, source: str, user_id: int | None, district: str | None = None) -> BuildingAssessment:
    row = db.scalar(select(BuildingAssessment).where(BuildingAssessment.osm_id == res["osm_id"])) or BuildingAssessment(osm_id=res["osm_id"])
    risk = res["risk"]
    row.lat, row.lon = res["center"]["lat"], res["center"]["lon"]
    row.name, row.address = res.get("name"), res.get("address") or row.address
    row.levels, row.height_m, row.year, row.area_m2 = res.get("levels"), res.get("height_m"), res.get("year"), res.get("area_m2")
    row.group = (res.get("ml") or {}).get("group")
    row.vulnerability_class, row.tier, row.risk_index = risk["vulnerability_class"], risk["tier"], risk["index"]
    row.confidence = risk["confidence"]
    if source == "click" or row.source != "click":  # оценка по клику — подробнее, атлас её не затирает
        row.source = source
        row.result = res
    if district:
        row.district = district
    row.created_by = row.created_by or user_id
    db.add(row)
    db.commit()
    return row


@router.post("/assess")
def assess_point(body: PointIn, db: DB, user: OptionalUser):
    ov = body.overrides.model_dump(exclude_none=True) if body.overrides else {}
    key = (round(body.lat, 5), round(body.lon, 5), tuple(sorted(ov.items())))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_S:
        return hit[1]
    try:
        site = _site_cache.get(key[:2]) or fetch(body.lat, body.lon, half_deg=0.0011, keep_tags=True)
        if len(_site_cache) > 200:
            _site_cache.clear()
        _site_cache[key[:2]] = site
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"OpenStreetMap не ответил: {e.__class__.__name__}")
    try:
        res = assess_site(db, site, body.lat, body.lon, address=None, overrides=ov)
    except AssessError as e:
        raise HTTPException(404, str(e))
    res["address"] = reverse_address(res["center"]["lat"], res["center"]["lon"])
    row = save_assessment(db, res, "click", user.id if user else None)
    res["id"] = row.id
    if len(_cache) > 300:
        _cache.clear()
    _cache[key] = (time.time(), res)
    return res


@router.get("/assess/recent")
def recent(db: DB, limit: int = 12):
    rows = db.scalars(select(BuildingAssessment).where(BuildingAssessment.source == "click")
                      .order_by(BuildingAssessment.updated_at.desc()).limit(min(limit, 50)))
    return [{"id": r.id, "osm_id": r.osm_id, "name": r.name, "address": r.address, "lat": r.lat, "lon": r.lon, "tier": r.tier,
             "risk_index": r.risk_index, "vulnerability_class": r.vulnerability_class, "levels": r.levels, "year": r.year,
             "updated_at": r.updated_at} for r in rows]


@router.get("/assess/{aid}")
def get_assessment(aid: int, db: DB):
    r = db.get(BuildingAssessment, aid)
    if not r or not r.result:
        raise HTTPException(404, "Оценка не найдена")
    return {**r.result, "id": r.id}


@router.get("/config/maps")
def maps_config():
    return {"google_maps_key": settings.google_maps_key or None}
