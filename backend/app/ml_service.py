"""Связка ML-модели с базой: обучающая выборка из каталога, версии модели, прогнозы."""
from __future__ import annotations

import time

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import ml
from .catalog_models import CatalogObject, MLModel
from .catalog_service import footprint, load_site, prefetch_for_list

TARGET = "structural_group"
MIN_SAMPLES = 12
# Меняется, когда меняются данные или признаки без роста числа объектов — модель переобучится при запуске.
# 2: заполнены материалы у 32 объектов каталога, расширен словарь материалов.
# 3: признаки «главный материал» (первый в списке), исправлен порядок материалов замка Осака.
# 4: у 7 зданий вместо начала строительства указан год завершения.
ML_DATA_VERSION = 4


def object_features(db: Session, o: CatalogObject, site: dict | None = None) -> dict:
    fp = footprint(site if site is not None else load_site(db, o))
    return ml.featurize(year=o.year, height_m=o.height_m, floors=o.floors, area_m2=fp["area_m2"] if fp else None,
                        materials=o.materials or [], building_type=o.building_type, lat=o.lat)


def training_samples(db: Session) -> list[dict]:
    rows = list(db.scalars(select(CatalogObject).where(CatalogObject.status == "published",
                                                      CatalogObject.structural_system.is_not(None)).order_by(CatalogObject.slug)))
    prefetch_for_list(db, rows)  # генпланы одним запросом, а не по запросу на объект
    out = []
    for o in rows:
        g = ml.SYSTEM_TO_GROUP.get(o.structural_system)
        if g:
            out.append({"slug": o.slug, "name": o.name_ru, "features": object_features(db, o), "label": g})
    return out


def train_and_save(db: Session, user_id: int | None, activate: bool = True) -> MLModel:
    samples = training_samples(db)
    if len(samples) < MIN_SAMPLES:
        raise ValueError(f"Нужно минимум {MIN_SAMPLES} объектов с указанной несущей системой, сейчас {len(samples)}")
    t0 = time.perf_counter()
    res = ml.train(samples)
    res["metrics"]["train_seconds"] = round(time.perf_counter() - t0, 2)
    res["metrics"]["sample_names"] = {s["slug"]: s["name"] for s in samples}
    res["metrics"]["data_version"] = ML_DATA_VERSION
    version = (db.scalar(select(func.max(MLModel.version))) or 0) + 1
    m = MLModel(version=version, algorithm="softmax-logreg + kNN", target=TARGET, features=ml.FEATURES,
                params=res["params"], metrics=res["metrics"], n_samples=len(samples), trained_by=user_id)
    db.add(m)
    db.flush()
    if activate:
        activate_model(db, m)
    db.commit()
    return m


def activate_model(db: Session, m: MLModel) -> None:
    db.execute(update(MLModel).values(active=False))
    m.active = True
    _active_cache.clear()


_active_cache: dict = {}


def active_params(db: Session) -> tuple[int, dict, dict] | None:
    """(версия, параметры, метрики) активной модели. Параметры большие — держим в памяти по id."""
    if "active_model_id" not in db.info:
        db.info["active_model_id"] = db.scalar(select(MLModel.id).where(MLModel.active.is_(True)))
    mid = db.info["active_model_id"]
    if not mid:
        return None
    if mid not in _active_cache:
        _active_cache.clear()
        m = db.get(MLModel, mid)
        _active_cache[mid] = (m.version, m.params, m.metrics)
    return _active_cache[mid]


def prediction_for_object(db: Session, o: CatalogObject) -> dict | None:
    """Для объекта из обучающей выборки — прогноз «вне обучения» (кросс-валидация), иначе — активная модель."""
    ap = active_params(db)
    if not ap:
        return None
    version, params, metrics = ap
    oof = metrics.get("oof", {}).get(o.slug)
    feats = object_features(db, o)
    full = ml.predict(params, feats)
    if oof:
        g = oof["logreg"]
        ok = ml.accepted_groups(o.structural_system, oof["label"])
        hybrid = len(ok) > 1
        out = {**full, "group": g, "label": ml.GROUPS[g], "probability": oof["logreg_p"],
               "structural_system": ml.GROUP_TO_SYSTEM[g], "out_of_fold": True, "truth": oof["label"],
               "truth_label": "смешанная: каменная кладка + железобетон" if hybrid else ml.GROUPS[oof["label"]],
               "correct": g in ok, "partial": hybrid and g in ok}
    else:
        out = {**full, "out_of_fold": False, "truth": None, "correct": None}
    out.update(version=version, algorithm="логистическая регрессия")
    out["similar"] = ml.similar(params, feats, exclude=o.slug)
    return out


def predict_features(db: Session, feats: dict) -> dict | None:
    ap = active_params(db)
    if not ap:
        return None
    version, params, _ = ap
    return {**ml.predict(params, feats), "version": version, "similar": ml.similar(params, feats, k=5)}
