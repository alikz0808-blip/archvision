"""Оценка здания по точке — на синтетическом квартале, без обращения к OSM."""
from app.assess import AssessError, assess_site
from app.db import SessionLocal

LAT, LON = 43.2389, 76.9455  # внутри демо-зоны Алматы (9 баллов)
D = 0.0001  # ~11 м по широте


def rect(x0, y0, x1, y1):
    return [[LAT + y0 * D, LON + x0 * D], [LAT + y0 * D, LON + x1 * D], [LAT + y1 * D, LON + x1 * D],
            [LAT + y1 * D, LON + x0 * D], [LAT + y0 * D, LON + x0 * D]]


SITE = {"center": [LAT, LON], "bbox": [], "retrieved": "test", "license": "test", "features": [
    {"id": "w1", "k": "building", "geom": rect(-2, -1, 2, 1), "tags": {"building": "apartments", "building:levels": "5",
                                                                       "start_date": "1935", "building:material": "brick"}},
    {"id": "w2", "k": "building", "geom": rect(2, -1, 4, 1), "tags": {"building": "yes", "building:levels": "12"}},  # примыкает
    {"id": "w3", "k": "green", "geom": rect(-2, 4, 2, 7)},
    {"id": "w4", "k": "road:residential", "geom": [[LAT - 2 * D, LON - 5 * D], [LAT - 2 * D, LON + 5 * D]]},
]}


def test_assess_masonry_old_building_with_neighbour(client):
    with SessionLocal() as db:
        r = assess_site(db, SITE, LAT, LON)
    crit = {c["key"]: c for c in r["criteria"]}
    assert r["osm_id"] == "w1" and r["levels"] == 5 and r["year"] == 1935
    assert crit["hazard"]["impact"] == "raises" and crit["era"]["impact"] == "raises"
    assert crit["pounding"]["impact"] == "raises"  # сосед на 7 этажей выше
    assert crit["evacuation"]["impact"] == "lowers"  # сквер в ~30 м
    assert r["risk"]["status"] == "screening" and r["risk"]["vulnerability_class"] in "AB"
    assert r["risk"]["tier"] == "high" and r["risk"]["index"] > 80


def test_user_overrides_change_assessment(client):
    with SessionLocal() as db:
        base = assess_site(db, SITE, LAT, LON)
        r = assess_site(db, SITE, LAT, LON, overrides={"material": "reinforced_concrete", "year": 1985})
    assert r["year"] == 1985 and r["overrides"]["material"] == "reinforced_concrete"
    assert r["risk"]["index"] <= base["risk"]["index"]
    ys = next(c for c in r["claims"] if c["attribute"] == "year_built")
    assert ys["evidence"][0]["source_kind"] == "user_asserted"


def test_no_building_here(client):
    with SessionLocal() as db:
        try:
            assess_site(db, SITE, LAT + 30 * D, LON + 30 * D)
            assert False
        except AssessError:
            pass


def test_assess_endpoint_validation_and_config(client):
    assert client.post("/api/assess", json={"lat": 100, "lon": 0}).status_code == 422
    assert client.post("/api/assess", json={"lat": 43.2, "lon": 76.9, "overrides": {"material": "magic"}}).status_code == 422
    assert client.post("/api/assess", json={"lat": 43.2, "lon": 76.9}).status_code == 502  # офлайн в тестах
    assert "google_maps_key" in client.get("/api/config/maps").json()
