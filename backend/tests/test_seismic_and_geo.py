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
    assert s.vulnerability_class == "C" and s.tier == "elevated" and not s.missing


def test_irregular_plan_adds_factor_and_raises_tier():
    s = m5_seismic.assess(claims(structural_system=("rc_frame", "registry", 1.0), plan_shape=("L", "osm", 0.9)), HAZARD)
    assert [f["code"] for f in s.factors] == ["plan_irregularity"] and s.tier == "high"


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
