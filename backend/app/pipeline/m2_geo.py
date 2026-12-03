"""M2 Геолокация: адрес (Nominatim) и атрибуты ближайшего здания OSM (Overpass)."""
from __future__ import annotations

import math
import re

import httpx

from ..config import settings
from .base import ModuleOutput, Snapshot, describe_http_error, ensure_online, ev

OSM_BUILDING_TYPES = {
    "apartments": "residential_multi", "residential": "residential_multi", "dormitory": "residential_multi",
    "house": "residential_single", "detached": "residential_single", "semidetached_house": "residential_single",
    "school": "school", "kindergarten": "school", "university": "school", "college": "school",
    "hospital": "hospital", "office": "office", "commercial": "commercial", "retail": "commercial",
    "industrial": "industrial", "warehouse": "industrial", "church": "religious", "mosque": "religious",
    "public": "public", "civic": "public", "government": "public",
}
OSM_MATERIALS = {
    "brick": "brick", "concrete": "concrete", "reinforced_concrete": "concrete", "panel": "concrete",
    "glass": "glass", "stone": "stone", "plaster": "plaster", "metal": "metal", "wood": "wood", "timber_framing": "wood",
}


def _dist_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _centroid(geom: list[dict]) -> tuple[float, float] | None:
    if not geom:
        return None
    return sum(p["lat"] for p in geom) / len(geom), sum(p["lon"] for p in geom) / len(geom)


def _plan_hint(geom: list[dict]) -> str | None:
    """Грубая оценка формы контура по числу вершин (замкнутый полигон OSM)."""
    n = len(geom) - 1 if geom and geom[0] == geom[-1] else len(geom)
    if n == 4:
        return "rectangular"
    if n == 6:
        return "L"
    return None if n < 4 else "irregular"


def _year(value: str | None) -> int | None:
    m = re.search(r"(1[6-9]\d\d|20[0-4]\d)", value or "")
    return int(m.group(1)) if m else None


def reverse_geocode(client: httpx.Client, lat: float, lon: float) -> tuple[dict, str]:
    url = f"{settings.nominatim_url}/reverse"
    r = client.get(url, params={"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 18, "accept-language": "ru"})
    r.raise_for_status()
    return r.json(), str(r.url)


def nearest_building(client: httpx.Client, lat: float, lon: float, radius_m: int = 40) -> tuple[dict | None, dict, str]:
    q = f'[out:json][timeout:20];way(around:{radius_m},{lat},{lon})["building"];out tags geom;'
    r = client.post(settings.overpass_url, data={"data": q})
    r.raise_for_status()
    payload = r.json()
    best, best_d = None, 1e9
    for el in payload.get("elements", []):
        c = _centroid(el.get("geometry", []))
        if c:
            d = _dist_m(lat, lon, *c)
            if d < best_d:
                best, best_d = el, d
    if best:
        best["_distance_m"] = round(best_d, 1)
    return best, payload, settings.overpass_url


def run(client: httpx.Client, lat: float | None, lon: float | None) -> ModuleOutput:
    if lat is None or lon is None:
        return ModuleOutput(status="skipped", note="Нет координат")
    ensure_online()
    snaps: list[Snapshot] = []
    evidence: list[dict] = []
    data: dict = {}
    notes = []

    try:
        rev, url = reverse_geocode(client, lat, lon)
        snaps.append(Snapshot("nominatim", url, rev, "ODbL"))
        if rev.get("display_name"):
            data["address"] = rev["display_name"]
            evidence.append(ev("address", rev["display_name"], "nominatim", "M2", 0.9, "Обратное геокодирование", len(snaps) - 1))
    except httpx.HTTPError as e:
        notes.append(f"Nominatim {describe_http_error(e)}")

    try:
        b, payload, url = nearest_building(client, lat, lon)
        snaps.append(Snapshot("osm", url, {"element": b} if b else {"elements": len(payload.get("elements", []))}, "ODbL"))
        si = len(snaps) - 1
        if b:
            tags = b.get("tags", {})
            dist = b.get("_distance_m", 0)
            # чем дальше контур от точки съёмки, тем меньше уверенность, что это то самое здание
            p_match = max(0.3, 1 - dist / 60)
            data["osm"] = {"id": b.get("id"), "distance_m": dist, "tags": tags}
            src = f"OSM way {b.get('id')}, {dist} м от точки"
            if tags.get("building:levels", "").isdigit():
                evidence.append(ev("floors", int(tags["building:levels"]), "osm", "M2", 0.95 * p_match, src, si))
            if y := _year(tags.get("start_date") or tags.get("building:start_date")):
                evidence.append(ev("year_built", y, "osm", "M2", 0.85 * p_match, src, si))
            if t := OSM_BUILDING_TYPES.get(tags.get("building", "")):
                evidence.append(ev("building_type", t, "osm", "M2", 0.8 * p_match, src, si))
            if m := OSM_MATERIALS.get(tags.get("building:material", "")):
                evidence.append(ev("facade_material", m, "osm", "M2", 0.8 * p_match, src, si))
            if tags.get("name"):
                evidence.append(ev("name", tags["name"], "osm", "M2", 0.9 * p_match, src, si))
            if hint := _plan_hint(b.get("geometry", [])):
                evidence.append(ev("plan_shape", hint, "osm", "M2", 0.55 * p_match, f"Форма контура: {src}", si))
        else:
            notes.append("В радиусе 40 м нет контура здания в OSM")
    except httpx.HTTPError as e:
        notes.append(f"Overpass {describe_http_error(e)}")

    # «partial» не кешируется: при следующем прогоне недоступный источник будет запрошен снова
    failed_calls = 2 - len(snaps)
    status = "failed" if not snaps else "partial" if failed_calls else "done"
    return ModuleOutput(status=status, data=data, evidence=evidence, snapshots=snaps, note="; ".join(notes) or None)
