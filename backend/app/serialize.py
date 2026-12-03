from .models import AnalysisRun, Building, Claim
from .pipeline.m5_seismic import TIER_LABELS
from .vocab import ATTRIBUTES

STATUS_LABELS = {"fact": "факт", "hypothesis": "гипотеза", "conflict": "конфликт", "verified": "проверено",
                 "rejected": "отклонено"}


def value_label(attribute: str, value) -> str:
    enum = ATTRIBUTES.get(attribute, (None, None, None, 0))[2]
    if enum and isinstance(value, str) and value in enum:
        return enum[value]
    return str(value)


def claim_out(c: Claim) -> dict:
    return {
        "id": c.id, "attribute": c.attribute, "label": ATTRIBUTES.get(c.attribute, (c.attribute,))[0],
        "value": c.value, "value_label": value_label(c.attribute, c.value),
        "alternatives": [{**a, "value_label": value_label(c.attribute, a["value"])} for a in c.alternatives],
        "confidence": c.confidence, "status": c.status, "status_label": STATUS_LABELS[c.status],
        "explanation": c.explanation,
        "evidence": [{"id": e.id, "source_kind": e.source_kind, "module": e.module, "value": e.value,
                      "value_label": value_label(c.attribute, e.value), "module_confidence": e.module_confidence,
                      "weight": e.weight, "excerpt": e.excerpt, "snapshot_id": e.snapshot_id} for e in c.evidence],
    }


def run_brief(r: AnalysisRun) -> dict:
    return {"id": r.id, "version": r.version, "mode": r.mode, "trigger": r.trigger, "status": r.status,
            "overall_confidence": r.overall_confidence, "started_at": r.started_at, "finished_at": r.finished_at,
            "risk_tier": r.risk.risk_tier if r.risk else None, "error": r.error}


def run_full(r: AnalysisRun) -> dict:
    risk = r.risk
    return {
        **run_brief(r),
        "building_id": r.building_id,
        "pipeline_version": r.pipeline_version,
        "model_versions": r.model_versions,
        "weakest_attribute": (r.model_versions or {}).get("weakest_attribute"),
        "modules": [{"module": m.module, "status": m.status, "note": m.note, "duration_ms": m.duration_ms,
                     "data": {k: v for k, v in (m.output.get("data") or {}).items() if k != "raw"}} for m in r.modules],
        "claims": [claim_out(c) for c in r.claims],
        "risk": None if not risk else {
            "tier": risk.risk_tier, "tier_label": TIER_LABELS[risk.risk_tier], "vulnerability_class": risk.vulnerability_class,
            "confidence": risk.confidence, "hazard": risk.hazard, "status": risk.status, "missing": risk.missing,
            "factors": [{"code": f.code, "severity": f.severity, "attribute": f.attribute, "note": f.note} for f in risk.factors],
        },
    }


def building_out(b: Building, favorite: bool = False) -> dict:
    latest = b.runs[-1] if b.runs else None
    photo = next((m for m in reversed(b.media) if m.kind == "photo"), None)
    return {"id": b.id, "title": b.title, "lat": b.lat, "lon": b.lon, "location_source": b.location_source,
            "created_at": b.created_at, "favorite": favorite, "photo_id": photo.id if photo else None,
            "latest_run": run_brief(latest) if latest else None, "runs": [run_brief(r) for r in b.runs]}
