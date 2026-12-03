"""Оркестратор прогона анализа.

MVP: модули выполняются последовательно в фоновом потоке. Граф зависимостей тот же, что в разделе 3.2:
M0 → (M2, M3) → M1 → слияние → M5. Повторный прогон без новых данных берёт выходы модулей из кеша
по (module, input_hash) и не обращается к внешним API повторно.
"""
from __future__ import annotations

import time
import traceback
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..fusion import EvidenceIn, fuse_all, overall_confidence, weakest_attribute
from ..models import (AnalysisRun, Claim, ClaimAssertion, Evidence, Media, ModuleResult, RiskAssessment, RiskFactor,
                      SeismicZone, SourceSnapshot, now)
from ..seed import reliability_map
from ..storage import media_bytes
from . import m0_ingest, m1_classify, m2_geo, m3_knowledge, m5_seismic
from .base import ModuleOutput, OfflineError, http_client, input_hash

PIPELINE_VERSION = "0.2.0"
FACADE_TO_MATERIAL = {"brick": "кирпич", "concrete": "бетон", "glass": "стекло", "stone": "камень", "wood": "дерево",
                      "metal": "сталь"}


def ml_structure_evidence(db: Session, fused: dict, lat: float | None):
    from .. import ml
    from ..ml_service import predict_features
    val = lambda k: fused[k].value if k in fused and fused[k].status != "conflict" else None  # noqa: E731
    known = [k for k in ("year_built", "floors", "facade_material", "building_type") if val(k) is not None]
    if not known:
        return None
    feats = ml.featurize(year=val("year_built"), floors=val("floors"), building_type=val("building_type"), lat=lat,
                         materials=[FACADE_TO_MATERIAL.get(val("facade_material"), "")] if val("facade_material") else [])
    pred = predict_features(db, feats)
    if not pred:
        return None
    # признаков меньше, чем у объектов каталога, — снижаем уверенность пропорционально
    p = round(pred["probability"] * (0.5 + 0.125 * len(known)), 3)
    ev = EvidenceIn(attribute="structural_system", value=pred["structural_system"], source_kind="ml_model", module="ML",
                    module_confidence=p, excerpt=f"Модель v{pred['version']}: «{pred['label']}», p={pred['probability']:.2f}; "
                                                 f"признаки: {', '.join(known)}")
    return ev, {k: pred[k] for k in ("group", "label", "probability", "probabilities", "version", "contributions")}


def _cached(db: Session, building_id: int, module: str, h: str) -> ModuleResult | None:
    return db.scalar(
        select(ModuleResult).join(AnalysisRun).where(
            AnalysisRun.building_id == building_id, ModuleResult.module == module,
            ModuleResult.input_hash == h, ModuleResult.status.in_(("done", "cached")),
        ).order_by(ModuleResult.id.desc()).limit(1))


def _run_module(db: Session, run: AnalysisRun, module: str, h: str, fn: Callable[[], ModuleOutput],
                cacheable: bool = True) -> dict:
    """Выполняет модуль (или берёт из кеша), сохраняет ModuleResult, возвращает его output."""
    if cacheable and (prev := _cached(db, run.building_id, module, h)):
        db.add(ModuleResult(run_id=run.id, module=module, status="cached", input_hash=h,
                            output=prev.output, note=prev.note, duration_ms=0))
        db.commit()
        return prev.output
    t0 = time.perf_counter()
    try:
        res = fn()
    except OfflineError as e:
        res = ModuleOutput(status="skipped", note=str(e))
    except Exception as e:  # модуль не должен ронять весь прогон
        res = ModuleOutput(status="failed", note=f"{e.__class__.__name__}: {e}")
    snap_ids = []
    for s in res.snapshots:
        row = SourceSnapshot(source_kind=s.source_kind, url=s.url, payload=s.payload, license=s.license)
        db.add(row)
        db.flush()
        snap_ids.append(row.id)
    for e in res.evidence:
        idx = e.pop("snapshot_index", None)
        e["snapshot_id"] = snap_ids[idx] if idx is not None and idx < len(snap_ids) else None
    output = {"data": res.data, "evidence": res.evidence}
    db.add(ModuleResult(run_id=run.id, module=module, status=res.status, input_hash=h, output=output,
                        note=res.note, duration_ms=int((time.perf_counter() - t0) * 1000)))
    db.commit()
    return output


def execute_run(run_id: int, session_factory: Callable[[], Session]) -> None:
    db = session_factory()
    try:
        run = db.get(AnalysisRun, run_id)
        run.status, run.started_at = "running", now()
        db.commit()
        building = run.building
        photo = db.scalar(select(Media).where(Media.building_id == building.id, Media.kind == "photo")
                          .order_by(Media.id.desc()).limit(1))
        image = media_bytes(photo)
        manual = ({"lat": building.lat, "lon": building.lon} if building.location_source == "manual" else None)

        evidence: list[dict] = []
        out0 = _run_module(db, run, "M0", input_hash(photo.sha256, manual), lambda: m0_ingest.run(image, manual))
        evidence += out0["evidence"]
        gps = out0["data"].get("gps")
        if building.lat is None and gps:
            building.lat, building.lon, building.location_source = gps["lat"], gps["lon"], "exif"
            db.commit()
        lat, lon = building.lat, building.lon

        with http_client() as http:
            out2 = _run_module(db, run, "M2", input_hash(round(lat or 0, 5), round(lon or 0, 5)),
                               lambda: m2_geo.run(http, lat, lon))
            evidence += out2["evidence"]
            if run.mode == "deep":
                out3 = _run_module(db, run, "M3", input_hash(round(lat or 0, 5), round(lon or 0, 5)),
                                   lambda: m3_knowledge.run(http, lat, lon))
                evidence += out3["evidence"]

        out1 = _run_module(db, run, "M1", input_hash(photo.sha256, settings.vision_model),
                           lambda: m1_classify.run(image))
        evidence += out1["evidence"]
        run.model_versions = {"M1": settings.vision_model, "pipeline": PIPELINE_VERSION}

        # ручные утверждения переносятся в каждую новую версию как свидетельства
        for a in db.scalars(select(ClaimAssertion).where(ClaimAssertion.building_id == building.id)):
            kind = "engineer_verified" if a.role_at_time == "engineer" else "user_asserted"
            evidence.append({"attribute": a.attribute, "value": a.value, "source_kind": kind, "module": "user",
                             "module_confidence": 1.0, "excerpt": a.comment or "Указано вручную", "snapshot_id": None})

        zones = list(db.scalars(select(SeismicZone)))
        hz_ev, hazard = m5_seismic.hazard_evidence(zones, lat, lon)
        evidence += [{**e, "snapshot_id": None} for e in hz_ev]

        rel = reliability_map(db)
        items = [EvidenceIn(attribute=e["attribute"], value=e["value"], source_kind=e["source_kind"], module=e["module"],
                            module_confidence=e["module_confidence"], excerpt=e.get("excerpt", ""),
                            snapshot_id=e.get("snapshot_id")) for e in evidence]
        fused = fuse_all(items, rel)
        # Обученная модель ArchVision: прогноз группы несущей системы по уже собранным признакам
        ml_ev = ml_structure_evidence(db, fused, lat)
        if ml_ev:
            items.append(ml_ev[0])
            fused = fuse_all(items, rel)
        db.add(ModuleResult(run_id=run.id, module="ML", status="done" if ml_ev else "skipped",
                            input_hash=input_hash(sorted((k, str(v.value)) for k, v in fused.items())),
                            output={"data": ml_ev[1] if ml_ev else {}},
                            note=None if ml_ev else "Модель не обучена или нет признаков для прогноза"))
        screening = m5_seismic.assess(fused, hazard)
        db.add(ModuleResult(run_id=run.id, module="M5", status="done", input_hash=input_hash(hazard, PIPELINE_VERSION),
                            output={"data": {"tier": screening.tier, "class": screening.vulnerability_class}},
                            note="; ".join(screening.missing) or None))

        for fc in fused.values():
            claim = Claim(run_id=run.id, attribute=fc.attribute, value=fc.value, alternatives=fc.alternatives,
                          confidence=fc.confidence, status=fc.status, explanation=fc.explanation)
            for e, w in fc.evidence:
                claim.evidence.append(Evidence(source_kind=e.source_kind, module=e.module, value=e.value,
                                               module_confidence=e.module_confidence, weight=round(w, 3),
                                               excerpt=e.excerpt, snapshot_id=e.snapshot_id))
            db.add(claim)

        risk = RiskAssessment(run_id=run.id, hazard=screening.hazard, vulnerability_class=screening.vulnerability_class,
                              risk_tier=screening.tier, confidence=screening.confidence, missing=screening.missing)
        for f in screening.factors:
            risk.factors.append(RiskFactor(**f))
        db.add(risk)

        run.overall_confidence = overall_confidence(fused)
        run.model_versions = {**run.model_versions, "weakest_attribute": weakest_attribute(fused)}
        run.status, run.finished_at = "done", now()
        db.commit()
    except Exception as e:
        db.rollback()
        run = db.get(AnalysisRun, run_id)
        if run:
            run.status, run.error, run.finished_at = "failed", f"{e.__class__.__name__}: {e}", now()
            db.commit()
        traceback.print_exc()
    finally:
        db.close()
