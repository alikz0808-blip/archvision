"""ML: статус и метрики модели, обучение, версии, песочница прогноза, обучающая выборка."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import ml, ml_unsupervised
from ..catalog_models import CatalogObject, MLModel
from ..deps import DB, CurrentUser, audit, need
from ..ml_service import MIN_SAMPLES, activate_model, object_features, predict_features, train_and_save, training_samples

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
    rows = list(db.scalars(select(CatalogObject).where(CatalogObject.status == "published").order_by(CatalogObject.slug)))
    if len(rows) < 6:
        raise HTTPException(409, "Нужно минимум 6 опубликованных объектов")
    items = [{"slug": o.slug, "name": o.name_ru, "city": o.city, "year": o.year, "features": object_features(db, o),
              "group": ml.SYSTEM_TO_GROUP.get(o.structural_system or ""),
              "photo": next((p.url for p in o.photos if p.kind == "photo"), None)} for o in rows]
    return ml_unsupervised.analyze(items, k)
