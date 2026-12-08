import httpx

from app.fusion import EvidenceIn, fuse_all
from app.pipeline import m2_geo, m5_seismic
from app.vocab import SOURCE_DEFAULTS

R = {k: r for k, (_, r) in SOURCE_DEFAULTS.items()}
HAZARD = {"status": "ok", "intensity": 9}


def claims(**vals):
    items = [EvidenceIn(attribute="seismic_intensity", value=9, source_kind="seismic_map", module="M5", module_confidence=1)]
    for k, (v, src, p) in vals.items():
        items.append(EvidenceIn(attribute=k, value=v, source_kind=src, module="T", module_confidence=p))
    return fuse_all(items, R)


def test_rc_frame_in_9_points_is_elevated():
    s = m5_seismic.assess(claims(structural_system=("rc_frame", "registry", 1.0)), HAZARD)
    assert s.vulnerability_class == "C" and s.tier == "elevated"
    assert all("неизвест" in m for m in s.missing)  # честно пишем, что год и этажность не учтены


def test_irregular_plan_adds_factor_and_raises_tier():
    base = m5_seismic.assess(claims(structural_system=("rc_frame", "registry", 1.0)), HAZARD)
    s = m5_seismic.assess(claims(structural_system=("rc_frame", "registry", 1.0), plan_shape=("L", "osm", 0.9)), HAZARD)
    assert [f["code"] for f in s.factors] == ["plan_irregularity"] and s.hazard["index"] > base.hazard["index"]


def test_low_confidence_structure_gives_insufficient_data():
    s = m5_seismic.assess(claims(structural_system=("rc_frame", "vision", 0.6)), HAZARD)  # w = 0.3 < 0.5
    assert s.tier == "insufficient_data" and s.missing


def test_pre_1957_masonry_is_more_vulnerable():
    s = m5_seismic.assess(claims(structural_system=("masonry_unreinforced", "registry", 1.0),
                                 year_built=(1935, "registry", 1.0)), HAZARD)
    assert s.vulnerability_class == "A"


def test_m2_parses_nominatim_and_overpass():
    def handler(req: httpx.Request):
        if "reverse" in str(req.url):
            return httpx.Response(200, json={"display_name": "улица Абая, 12, Алматы"})
        return httpx.Response(200, json={"elements": [{
            "id": 42, "tags": {"building": "apartments", "building:levels": "9", "start_date": "1987"},
            "geometry": [{"lat": 43.2380, "lon": 76.8890}, {"lat": 43.2382, "lon": 76.8890},
                         {"lat": 43.2382, "lon": 76.8894}, {"lat": 43.2380, "lon": 76.8894}, {"lat": 43.2380, "lon": 76.8890}]}]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        from app.config import settings
        prev, settings.offline = settings.offline, False
        try:
            out = m2_geo.run(c, 43.2381, 76.8892)
        finally:
            settings.offline = prev
    got = {x["attribute"]: x["value"] for x in out.evidence}
    assert out.status == "done"
    assert got["floors"] == 9 and got["year_built"] == 1987 and got["building_type"] == "residential_multi"
    assert got["plan_shape"] == "rectangular" and got["address"].startswith("улица Абая")
    assert len(out.snapshots) == 2


def test_floors_regression_beats_baseline_and_predicts():
    from app import ml_regression as reg
    m = reg.summary()
    assert m and m["metrics"]["knn"]["mae"] < m["metrics"]["baseline"]["mae"]
    assert m["metrics"]["knn"]["r2"] > 0.5
    big = reg.predict_floors(43.238, 76.945, 1500, "apartments")["floors"]
    house = reg.predict_floors(43.20, 76.85, 120, "house")["floors"]
    assert big > house >= 1
    assert not reg.in_area(35.68, 139.76)  # модель только для Алматы


def test_anomaly_detector_flags_feet_instead_of_metres():
    from app import ml, ml_anomaly
    items = [{"slug": f"b{i}", "name": f"b{i}", "year": 1950 + i, "height_m": 3.2 * (2 + i % 9), "floors": 2 + i % 9,
              "building_type": "office", "structural_system": "rc_frame",
              "features": ml.featurize(year=1950 + i, height_m=3.2 * (2 + i % 9), floors=2 + i % 9, area_m2=400 + 30 * i,
                                       materials=["бетон"], lat=43.2)} for i in range(30)]
    items.append({"slug": "tower", "name": "tower", "year": 1998, "height_m": 1483.0, "floors": 88, "building_type": "office",
                  "structural_system": "rc_frame",
                  "features": ml.featurize(year=1998, height_m=1483.0, floors=88, area_m2=900, materials=["бетон"], lat=3.1)})
    res = ml_anomaly.analyze(items)
    top = res["items"][0]
    assert top["slug"] == "tower" and top["outlier"]
    assert any(x["code"] == "floor_height_high" for x in top["issues"])


def test_timber_needs_wood_evidence_for_city_buildings():
    from app import ml
    classes = ["masonry", "concrete", "steel", "timber"]
    adj, changed = ml.domain_adjust([0.1, 0.2, 0.05, 0.65], classes, ml.featurize(area_m2=60, lat=43.2))
    assert changed and adj[3] == 0 and abs(sum(adj) - 1) < 1e-9 and adj[1] > adj[0]
    same, changed = ml.domain_adjust([0.1, 0.2, 0.05, 0.65], classes, ml.featurize(area_m2=60, materials=["древесина"], lat=43.2))
    assert not changed and same[3] == 0.65
