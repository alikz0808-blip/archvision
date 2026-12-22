"""Атлас города: сборка на синтетическом районе (без Overpass) и API поверх готового файла."""
from app import atlas
from app.db import SessionLocal
from app.ml_service import active_params

LAT, LON = 43.25, 76.93
D = 0.0001


def way(i, x0, y0, x1, y1, **tags):
    pts = [(y0, x0), (y0, x1), (y1, x1), (y1, x0), (y0, x0)]
    return {"id": i, "tags": tags, "geometry": [{"lat": LAT + y * D, "lon": LON + x * D} for y, x in pts]}


DISTRICT = {"Тестовый район": [[(LAT - 0.01, LON - 0.01), (LAT - 0.01, LON + 0.01), (LAT + 0.01, LON + 0.01), (LAT + 0.01, LON - 0.01)]]}
ELS = [
    way(1, 0, 0, 3, 2, building="apartments", **{"building:levels": "9"}),
    way(2, 3, 0, 5, 2, building="apartments", **{"building:levels": "2"}),  # делит вершины с №1 → соударение
    way(3, 10, 10, 13, 13, building="house"),
    way(4, 20, 20, 21, 21, building="yes"),  # маленькое отдельное здание
    {"id": 5, "tags": {"building": "yes"}, "geometry": [{"lat": LAT + 0.5, "lon": LON + 0.5}] * 4},  # вне района
]


def test_build_and_api(client, tmp_path, monkeypatch):
    with SessionLocal() as db:
        _, params, _ = active_params(db)
    monkeypatch.setattr(atlas, "FILE", tmp_path / "atlas.json.gz")
    monkeypatch.setattr(atlas, "fetch_districts", lambda: DISTRICT)
    monkeypatch.setattr(atlas, "fetch_tiles", lambda log=print: ELS)
    atlas.load.cache_clear()
    try:
        meta = atlas.build(params, log=lambda *_: None)
        atlas.load.cache_clear()
        assert meta["districts"] == ["Тестовый район"]
        s = client.get("/api/atlas/summary").json()
        assert s["city"]["buildings"] == 4 and s["city"]["pounding"] == 2
        assert s["city"]["residents"] > 0 and sum(s["city"]["tiers"].values()) == 4
        # жители откалиброваны под официальную численность города, районы в сумме дают город
        assert abs(s["city"]["residents"] - atlas.POPULATION_OFFICIAL) <= 2
        assert abs(sum(d["residents"] for d in s["districts"]) - s["city"]["residents"]) <= len(s["districts"])
        b = client.get("/api/atlas/buildings", params={"s": LAT - 0.01, "w": LON - 0.01, "n": LAT + 0.01, "e": LON + 0.01}).json()
        assert b["total"] == 4 and {x["vc"] for x in b["items"]} <= set("ABCDEF")
        assert client.get("/api/atlas/grid").status_code == 200
        assert "Тестовый район" in client.get("/api/atlas/districts").json()
        assert client.get("/api/atlas/buildings", params={"s": 43, "w": 76, "n": 44, "e": 77}).status_code == 422
    finally:
        atlas.load.cache_clear()


def test_atlas_missing_gives_404(client, tmp_path, monkeypatch):
    monkeypatch.setattr(atlas, "FILE", tmp_path / "none.json.gz")
    atlas.load.cache_clear()
    try:
        assert client.get("/api/atlas/summary").status_code == 404
    finally:
        atlas.load.cache_clear()


def test_residents_of_untyped_buildings():
    r = atlas.residents_of
    yes = {"building": "yes"}
    assert r(yes, 120, 1, True) == atlas.PERSONS_PER_HOUSE          # без типа, размер частного дома
    assert r(yes, 30, 1, True) == 0                                 # сарай или гараж
    assert r(yes, 1000, 1, True) == 0                               # крупное низкое — скорее склад
    assert r(yes, 1000, 5, False) == 1000 * 5 * 0.75 / 25           # крупное многоэтажное — квартиры
    assert r({**yes, "shop": "mall"}, 1000, 5, False) == 0          # явно нежилое
    assert r({"building": "school"}, 1000, 4, False) == 0
    assert r({"building": "house"}, 500, 2, False) == atlas.PERSONS_PER_HOUSE
