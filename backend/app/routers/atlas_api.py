"""Сейсмический атлас города: сводка по районам, сетка для тепловой карты, здания в видимой области."""
from fastapi import APIRouter, HTTPException, Query

from .. import atlas

router = APIRouter(prefix="/api/atlas")


def _need(x):
    if x is None:
        raise HTTPException(404, "Атлас ещё не собран: запустите backend/scripts/build_atlas.py")
    return x


@router.get("/summary")
def summary():
    return _need(atlas.summary())


@router.get("/districts")
def districts():
    return _need(atlas.districts_geo())


@router.get("/grid")
def grid(cell: int = Query(600, ge=200, le=3000)):
    return _need(atlas.grid(cell))


@router.get("/buildings")
def buildings(s: float, w: float, n: float, e: float, limit: int = Query(4000, ge=100, le=8000)):
    if n - s > 0.2 or e - w > 0.3:
        raise HTTPException(422, "Слишком большая область: приблизьте карту")
    return _need(atlas.buildings_in(s, w, n, e, limit))
