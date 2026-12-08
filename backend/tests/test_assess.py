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
    assert r["risk"]["tier"] == "high" and r["risk"]["index"] >= 60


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


def test_macroseismic_reacts_to_year_floors_and_material():
    """Замечание на защите: индекс почти везде 67 и не менялся от года и этажности. Теперь — меняется."""
    from app.pipeline.m5_seismic import macroseismic as m
    old, new = m("rc_frame", 9, 1965, 9)["index"], m("rc_frame", 9, 2020, 9)["index"]
    low, tall = m("rc_frame", 9, 1990, 2)["index"], m("rc_frame", 9, 1990, 20)["index"]
    assert old > new + 10 and tall > low + 10
    # дерево и сталь при той же балльности повреждаются меньше кладки и самана
    wood, brick, adobe = (m(s, 9, 1960, 2)["index"] for s in ("timber", "masonry_unreinforced", "adobe"))
    assert wood < brick < adobe and m("timber", 9, 1960, 2)["vulnerability_class"] in "DE"
    # разные зоны — разный риск
    assert m("rc_frame", 7, 1990, 5)["index"] < m("rc_frame", 9, 1990, 5)["index"] - 20
    assert len({m("rc_frame", 9, y, f)["index"] for y in (1950, 1965, 1975, 1990, 2010, 2020) for f in (2, 5, 9, 16)}) >= 10


def test_index_is_monotonic_in_year_and_floors_for_every_system():
    from app.pipeline.m5_seismic import V_BASE, macroseismic as m
    for s in V_BASE:
        by_year = [m(s, 9, y, 2)["v"] for y in range(1930, 2026, 5)]  # 2 эт.: саман при 5 эт. упирается в V = 1
        assert all(a > b for a, b in zip(by_year, by_year[1:])), s        # новее — устойчивее
        by_floors = [m(s, 9, 1990, f)["v"] for f in (1, 2, 3, 5, 9, 16)]
        assert all(a < b for a, b in zip(by_floors, by_floors[1:])), s    # выше — уязвимее
    assert m("adobe", 9, 1990, 2)["index"] > m("masonry_unreinforced", 9, 1990, 2)["index"] \
        > m("rc_frame", 9, 1990, 2)["index"] > m("timber", 9, 1990, 2)["index"] > m("steel_frame", 9, 1990, 2)["index"]


def test_mixture_is_between_systems_and_monotonic():
    from app.pipeline.m5_seismic import macroseismic as m, mixture
    probs = {"masonry_unreinforced": 0.5, "rc_frame": 0.3, "steel_frame": 0.2}
    mx = mixture(probs, 9, 1990, 5)["index"]
    assert m("steel_frame", 9, 1990, 5)["index"] < mx < m("masonry_unreinforced", 9, 1990, 5)["index"]
    years = [mixture(probs, 9, y, 5)["index"] for y in (1930, 1960, 1990, 2020)]
    floors = [mixture(probs, 9, 1990, f)["index"] for f in (1, 3, 9, 25)]
    assert years == sorted(years, reverse=True) and len(set(years)) == 4
    assert floors == sorted(floors) and len(set(floors)) == 4
