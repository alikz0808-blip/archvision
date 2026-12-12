"""ML: статус и метрики модели, обучение, версии, песочница прогноза, обучающая выборка."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from .. import ml, ml_anomaly, ml_regression, ml_unsupervised
from ..catalog_models import CatalogObject, MLModel
from ..deps import DB, CurrentUser, audit, need
from ..catalog_service import prefetch_for_list
from ..ml_service import (MIN_SAMPLES, activate_model, active_params, object_features, predict_features, train_and_save,
                          training_samples)

router = APIRouter(prefix="/api/ml")


def _model_out(m: MLModel, full: bool = False) -> dict:
    met = m.metrics
    d = {"id": m.id, "version": m.version, "algorithm": m.algorithm, "n_samples": m.n_samples, "active": m.active,
         "trained_at": m.trained_at, "accuracy": met["logreg"]["accuracy"], "macro_f1": met["logreg"]["macro_f1"],
         "knn_accuracy": met["knn"]["accuracy"], "baseline_accuracy": met["baseline"]["accuracy"]}
    if full:
        d["metrics"] = {k: v for k, v in met.items() if k != "oof"}
        names = met.get("sample_names", {})
        d["predictions"] = [{"slug": s, "name": names.get(s, s), **v} for s, v in met.get("oof", {}).items()]
    return d


@router.get("/status")
def status(db: DB):
    models = list(db.scalars(select(MLModel).order_by(MLModel.version.desc())))
    active = next((m for m in models if m.active), None)
    return {"active": _model_out(active, full=True) if active else None, "versions": [_model_out(m) for m in models],
            "groups": ml.GROUPS, "features": [{"key": f, "label": ml.FEATURE_LABELS[f]} for f in ml.FEATURES],
            "min_samples": MIN_SAMPLES, "available_samples": len(training_samples(db))}


@router.get("/dataset")
def dataset(db: DB):
    return [{"slug": s["slug"], "name": s["name"], "label": s["label"], "label_ru": ml.GROUPS[s["label"]],
             "features": s["features"]} for s in training_samples(db)]


@router.post("/train")
def train(db: DB, user: CurrentUser):
    need(user, "ml_train")
    try:
        m = train_and_save(db, user.id)
    except ValueError as e:
        raise HTTPException(409, str(e))
    audit(db, user, "train", "ml_model", m.id, version=m.version, accuracy=m.metrics["logreg"]["accuracy"])
    db.commit()
    return _model_out(m, full=True)


@router.post("/models/{mid}/activate")
def activate(mid: int, db: DB, user: CurrentUser):
    need(user, "ml_train")
    m = db.get(MLModel, mid)
    if not m:
        raise HTTPException(404, "Версия не найдена")
    if len(m.params.get("mean", [])) != len(ml.FEATURES):
        raise HTTPException(409, "Эта версия обучена на другом наборе признаков — переобучите модель")
    activate_model(db, m)
    audit(db, user, "activate", "ml_model", m.id, version=m.version)
    db.commit()
    return {"ok": True}


class PredictIn(BaseModel):
    year: int | None = Field(None, ge=-3000, le=2100)
    height_m: float | None = Field(None, ge=0, le=1500)
    floors: int | None = Field(None, ge=0, le=250)
    area_m2: float | None = Field(None, ge=0, le=2_000_000)
    materials: list[str] = []
    building_type: str | None = None
    lat: float | None = Field(None, ge=-90, le=90)


@router.post("/predict")
def predict(body: PredictIn, db: DB):
    res = predict_features(db, ml.featurize(**body.model_dump()))
    if not res:
        raise HTTPException(409, "Модель ещё не обучена")
    names = {o.slug: (o.name_ru, o.city, next((p.url for p in o.photos if p.kind == "photo"), None))
             for o in db.scalars(select(CatalogObject).where(CatalogObject.slug.in_([s["slug"] for s in res["similar"]])))}
    res["similar"] = [{**s, "name_ru": names.get(s["slug"], (s["slug"],))[0],
                       "city": names.get(s["slug"], (None, None))[1], "photo": names.get(s["slug"], (None, None, None))[2]}
                      for s in res["similar"]]
    return res


@router.get("/clusters")
def clusters(db: DB, k: int | None = None):
    """Обучение без учителя по всем опубликованным объектам (метки не используются при кластеризации)."""
    rows = list(db.scalars(select(CatalogObject).where(CatalogObject.status == "published").order_by(CatalogObject.slug)
                           .options(selectinload(CatalogObject.photos))))
    prefetch_for_list(db, rows)
    if len(rows) < 6:
        raise HTTPException(409, "Нужно минимум 6 опубликованных объектов")
    items = [{"slug": o.slug, "name": o.name_ru, "city": o.city, "year": o.year, "features": object_features(db, o),
              "group": ml.SYSTEM_TO_GROUP.get(o.structural_system or ""),
              "photo": next((p.url for p in o.photos if p.kind == "photo"), None)} for o in rows]
    return ml_unsupervised.analyze(items, k)


@router.get("/anomalies")
def anomalies(db: DB):
    """Поиск аномалий и вероятных ошибок в записях каталога."""
    rows = list(db.scalars(select(CatalogObject).where(CatalogObject.status == "published").order_by(CatalogObject.slug)
                           .options(selectinload(CatalogObject.photos))))
    prefetch_for_list(db, rows)
    if len(rows) < 12:
        raise HTTPException(409, "Нужно минимум 12 опубликованных объектов")
    items = [{"slug": o.slug, "name": o.name_ru, "city": o.city, "year": o.year, "height_m": o.height_m, "floors": o.floors,
              "building_type": o.building_type, "structural_system": o.structural_system, "features": object_features(db, o),
              "photo": next((p.url for p in o.photos if p.kind == "photo"), None)} for o in rows]
    disputes = {}
    systems = {o.slug: o.structural_system for o in rows}
    if ap := active_params(db):
        for slug, v in ap[2].get("oof", {}).items():
            if v["logreg"] not in ml.accepted_groups(systems.get(slug), v["label"]):
                disputes[slug] = {"predicted": v["logreg"], "p": v["logreg_p"],
                                  "agree": sum(v.get(a) == v["logreg"] for a in ("knn", "tree", "mlp"))}
    return ml_anomaly.analyze(items, disputes)


@router.get("/regression")
def regression():
    """Регрессия этажности: метрики кросс-валидации, сравнение алгоритмов, примеры."""
    s = ml_regression.summary()
    if not s:
        raise HTTPException(404, "Модель этажности не обучена (scripts/train_regression.py)")
    return s


@router.get("/regression/predict")
def regression_predict(lat: float, lon: float, area_m2: float = Query(gt=0, le=200_000), building: str | None = None):
    if not ml_regression.in_area(lat, lon):
        raise HTTPException(422, "Модель обучена только на зданиях Алматы")
    return ml_regression.predict_floors(lat, lon, area_m2, building)


@router.get("/active-learning")
def active_learning(db: DB):
    """Что разметить в первую очередь: объекты без метки — по неуверенности модели; размеченные — где модель спорит с меткой."""
    ap = active_params(db)
    if not ap:
        raise HTTPException(409, "Модель ещё не обучена")
    version, params, metrics = ap
    rows = list(db.scalars(select(CatalogObject).where(CatalogObject.status == "published").options(selectinload(CatalogObject.photos))))
    prefetch_for_list(db, rows)
    by_slug = {o.slug: o for o in rows}
    unlabeled = []
    for o in rows:
        if o.structural_system:
            continue
        p = ml.predict(params, object_features(db, o))
        ranked = sorted(p["probabilities"].items(), key=lambda kv: -kv[1])
        unlabeled.append({"id": o.id, "slug": o.slug, "name": o.name_ru, "city": o.city, "year": o.year,
                          "photo": next((ph.url for ph in o.photos if ph.kind == "photo"), None),
                          "entropy": round(ml.entropy(p["probabilities"]), 3),
                          "margin": round(ranked[0][1] - (ranked[1][1] if len(ranked) > 1 else 0), 3),
                          "top": [{"group": g, "label": ml.GROUPS[g], "p": v} for g, v in ranked[:2]],
                          "votes": {"logreg": p["group"], "knn": p["knn_group"], "tree": p.get("tree_group"), "mlp": p.get("mlp_group")}})
    unlabeled.sort(key=lambda r: -r["entropy"])
    disputes = []
    for slug, v in metrics.get("oof", {}).items():
        o = by_slug.get(slug)
        if not o or v["logreg"] in ml.accepted_groups(o.structural_system, v["label"]):
            continue
        agree = sum(v.get(a) == v["logreg"] for a in ("knn", "tree", "mlp"))
        disputes.append({"id": o.id, "slug": slug, "name": o.name_ru, "label": v["label"], "label_ru": ml.GROUPS[v["label"]],
                         "predicted": v["logreg"], "predicted_ru": ml.GROUPS[v["logreg"]], "p": v["logreg_p"],
                         "agree": agree, "structural_system": o.structural_system, "note": o.structural_note})
    disputes.sort(key=lambda r: (-r["agree"], -r["p"]))
    history = [{"version": m.version, "n": m.n_samples, "accuracy": m.metrics["logreg"]["accuracy"],
                "trained_at": m.trained_at} for m in db.scalars(select(MLModel).order_by(MLModel.version))]
    return {"version": version, "unlabeled": unlabeled, "disputes": disputes, "history": history}


@router.get("/learning-curve")
def learning_curve(db: DB):
    samples = training_samples(db)
    n = len(samples)
    if n < MIN_SAMPLES:
        raise HTTPException(409, f"Нужно минимум {MIN_SAMPLES} размеченных объектов")
    key = tuple((s["slug"], s["label"]) for s in samples)
    if key not in _curve_cache:  # расчёт ~8 с; пока разметка не менялась, отдаём сохранённый
        _curve_cache.clear()
        sizes = sorted({max(12, round(n * f)) for f in (0.3, 0.45, 0.6, 0.75, 0.9, 1.0)})
        _curve_cache[key] = ml.learning_curve(samples, sizes)
    return {"points": _curve_cache[key], "total": n}


_curve_cache: dict = {}
