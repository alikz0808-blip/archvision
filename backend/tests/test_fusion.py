import pytest

from app.fusion import EvidenceIn, fuse_attribute, overall_confidence, fuse_all
from app.vocab import SOURCE_DEFAULTS

R = {k: r for k, (_, r) in SOURCE_DEFAULTS.items()}


def e(attr, value, src, p=1.0):
    return EvidenceIn(attribute=attr, value=value, source_kind=src, module="T", module_confidence=p)


def test_single_weak_evidence_confidence_equals_weight_and_is_hypothesis():
    c = fuse_attribute("structural_system", [e("structural_system", "rc_frame", "vision", 0.8)], R)
    assert c.confidence == pytest.approx(0.5 * 0.8, abs=0.01)
    assert c.status == "hypothesis"
    assert "фото" in c.explanation


def test_agreeing_independent_sources_increase_confidence():
    one = fuse_attribute("structural_system", [e("structural_system", "rc_frame", "vision", 0.8)], R)
    two = fuse_attribute("structural_system", [e("structural_system", "rc_frame", "vision", 0.8),
                                               e("structural_system", "rc_frame", "registry", 0.95)], R)
    assert two.confidence > one.confidence
    assert two.status == "fact"


def test_strong_disagreeing_sources_are_conflict_not_silently_resolved():
    c = fuse_attribute("structural_system", [e("structural_system", "rc_frame", "registry", 0.9),
                                             e("structural_system", "rc_wall", "wikidata", 0.95)], R)
    assert c.status == "conflict"
    assert {a["value"] for a in c.alternatives} == {"rc_wall"} or {a["value"] for a in c.alternatives} == {"rc_frame"}


def test_numeric_weighted_median_and_conflict():
    ok = fuse_attribute("floors", [e("floors", 9, "osm", 0.95), e("floors", 9, "vision", 0.9)], R)
    assert ok.value == 9 and ok.status != "conflict"
    bad = fuse_attribute("year_built", [e("year_built", 1965, "wikidata", 0.9), e("year_built", 1991, "registry", 0.9)], R)
    assert bad.status == "conflict"


def test_unknown_values_are_ignored():
    assert fuse_attribute("plan_shape", [e("plan_shape", "unknown", "vision", 0.9)], R) is None


def test_engineer_verification_wins():
    c = fuse_attribute("floors", [e("floors", 9, "vision", 0.7), e("floors", 9, "engineer_verified", 1.0)], R)
    assert c.status == "verified" and c.confidence >= 0.95


def test_overall_confidence_counts_missing_attributes_as_zero():
    claims = fuse_all([e("location", "43.2, 76.9", "exif", 1.0)], R)
    oc = overall_confidence(claims)
    assert 0 < oc < 0.25  # есть только геопривязка (вес 0.2)
