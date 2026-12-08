"""Регрессия — вторая задача обучения с учителем (первая — классификация несущей системы в ml.py).

У большинства зданий Алматы в OpenStreetMap не указана этажность, а от неё зависит индекс уязвимости.
Модель оценивает этажность по тому, что известно всегда: месту на карте, площади пятна и типу здания.
Обучение — на 15 тыс. зданиях Алматы, у которых этажность в OSM указана.

Алгоритмы (с нуля, на numpy):
- гребневая регрессия (линейная + L2), решение в закрытом виде w = (XᵀX + λI)⁻¹ Xᵀy;
- k ближайших соседей для регрессии (среднее соседей с весами 1/расстояние) — основная модель:
  соседи ищутся по координатам, площади и типу, то есть «такие же здания в том же квартале»;
- базовая линия — медиана обучающей выборки.
Оценка — k-блочная кросс-валидация: MAE (средняя абсолютная ошибка), R² и доля «попаданий».
"""
from __future__ import annotations

import gzip
import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import ml

FILE = Path(__file__).resolve().parent / "showcase" / "regression_floors.json.gz"
KNN_K = 10
BBOX = (43.12, 76.74, 43.41, 77.17)  # Алматы: модель обучена только здесь


def in_area(lat: float, lon: float) -> bool:
    return BBOX[0] <= lat <= BBOX[2] and BBOX[1] <= lon <= BBOX[3]


# ---------------- общие алгоритмы ----------------
def ridge_fit(X: np.ndarray, y: np.ndarray, lam: float = 1.0) -> tuple[np.ndarray, float, np.ndarray, np.ndarray]:
    mean, std = X.mean(axis=0), X.std(axis=0)
    std[std == 0] = 1.0
    Xs = (X - mean) / std
    y0 = y.mean()
    w = np.linalg.solve(Xs.T @ Xs + lam * np.eye(X.shape[1]), Xs.T @ (y - y0))
    return w, float(y0), mean, std


def ridge_predict(model, X: np.ndarray) -> np.ndarray:
    w, b, mean, std = model
    return ((X - mean) / std) @ w + b


def knn_regress(Xtr: np.ndarray, ytr: np.ndarray, X: np.ndarray, k: int = 10) -> np.ndarray:
    out = np.empty(len(X))
    for s in range(0, len(X), 512):  # пачками, чтобы матрица расстояний не съела память
        d = np.sqrt(((X[s:s + 512, None, :] - Xtr[None, :, :]) ** 2).sum(axis=2))
        idx = np.argpartition(d, min(k, d.shape[1] - 1), axis=1)[:, :k]
        dd = np.take_along_axis(d, idx, axis=1)
        w = 1 / (dd + 1e-3)
        out[s:s + 512] = (ytr[idx] * w).sum(axis=1) / w.sum(axis=1)
    return out


def folds_of(n: int, k: int, seed: int = 7) -> np.ndarray:
    return np.random.default_rng(seed).permutation(n) % k


def scores(y: np.ndarray, p: np.ndarray, tol: float) -> dict:
    err = np.abs(y - p)
    ss = ((y - y.mean()) ** 2).sum() or 1.0
    return {"mae": round(float(err.mean()), 2), "median_ae": round(float(np.median(err)), 2),
            "r2": round(float(1 - ((y - p) ** 2).sum() / ss), 3), "within": round(float((err <= tol).mean()), 3)}


# ---------------- этажность зданий Алматы (обучение на OSM) ----------------
FLOOR_TYPES = {"apartments": ("apartments", "residential", "dormitory"),
               "house": ("house", "detached", "semidetached_house", "terrace", "bungalow"),
               "commercial": ("retail", "commercial", "office", "hotel", "supermarket"),
               "education": ("school", "kindergarten", "university", "college"),
               "industrial": ("industrial", "warehouse", "garage", "garages", "shed", "service")}
FLOOR_FEATURES = ["log_area", "compactness", "log_vertices", *[f"t_{t}" for t in FLOOR_TYPES], "t_unknown",
                  "cell_mean", "cell_n", "dist_center"]
FLOOR_LABELS = {"log_area": "Площадь пятна (лог.)", "compactness": "Компактность формы", "log_vertices": "Число углов (лог.)",
                "t_apartments": "Тип: многоквартирный", "t_house": "Тип: частный дом", "t_commercial": "Тип: торговля/офис",
                "t_education": "Тип: школа/вуз", "t_industrial": "Тип: склад/гараж", "t_unknown": "Тип не указан",
                "cell_mean": "Этажность соседей (квартал 300 м)", "cell_n": "Плотность застройки", "dist_center": "Удалённость от центра"}
CELL = (0.0027, 0.0037)       # ≈ 300 × 300 м на широте Алматы
CENTER = (43.2567, 76.9286)   # площадь Республики


def cell_of(lat: float, lon: float) -> str:
    return f"{int(lat // CELL[0])}:{int(lon // CELL[1])}"


def _cell_stat(grid: dict, lat: float, lon: float, own: float | None = None) -> tuple[float, float]:
    """Средний лог. этажности в клетке и 8 соседних (без самого здания, если оно в обучении)."""
    ci, cj = int(lat // CELL[0]), int(lon // CELL[1])
    s = n = 0.0
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            g = grid.get(f"{ci + di}:{cj + dj}")
            if g:
                s, n = s + g[0], n + g[1]
    if own is not None:
        s, n = s - own, n - 1
    return (s / n, n) if n > 0 else (None, 0)


def floor_features(area: float, compactness: float, vertices: int, building: str | None, lat: float, lon: float,
                   grid: dict, global_mean: float, own: float | None = None) -> list[float]:
    t = next((k for k, vals in FLOOR_TYPES.items() if building in vals), None)
    cm, cn = _cell_stat(grid, lat, lon, own)
    dist = math.hypot((lat - CENTER[0]) * 111.0, (lon - CENTER[1]) * 81.0)
    return [math.log1p(area), compactness, math.log(max(vertices, 3)), *[1.0 if t == k else 0.0 for k in FLOOR_TYPES],
            1.0 if t is None else 0.0, cm if cm is not None else global_mean, math.log1p(cn), math.log1p(dist)]


def type_of(building: str | None) -> str | None:
    return next((k for k, vals in FLOOR_TYPES.items() if building in vals), None)


def knn_point(lat: float, lon: float, area: float, building: str | None) -> list[float]:
    """Пространство соседей: километры по широте и долготе, лог. площади и тип (1 = «тот же тип»)."""
    t = type_of(building)
    return [lat * 111.0, lon * 81.0, math.log1p(area), *[1.0 if t == k else 0.0 for k in FLOOR_TYPES]]


def train_floors(rows: list[dict], k_folds: int = 5, knn_k: int = KNN_K) -> dict:
    """rows: [{lat, lon, area, compactness, vertices, building, levels}] — здания OSM с указанной этажностью.
    Цель — логарифм этажности: ошибка «3 вместо 2» важнее, чем «25 вместо 24»."""
    y = np.log(np.array([r["levels"] for r in rows], dtype=float))
    P = np.array([knn_point(r["lat"], r["lon"], r["area"], r.get("building")) for r in rows])
    folds = folds_of(len(rows), k_folds)
    pred = {a: np.zeros(len(rows)) for a in ("knn", "ridge", "baseline")}
    for f in range(k_folds):
        tr, te = np.where(folds != f)[0], np.where(folds == f)[0]
        pred["knn"][te] = knn_regress(P[tr], y[tr], P[te], knn_k)
        grid = _grid([rows[i] for i in tr], y[tr])   # «этажность квартала» — только по обучающим зданиям
        gm = float(y[tr].mean())
        model = ridge_fit(np.array([_ff(rows[i], grid, gm, y[i]) for i in tr]), y[tr])
        pred["ridge"][te] = ridge_predict(model, np.array([_ff(rows[i], grid, gm) for i in te]))
        pred["baseline"][te] = np.median(y[tr])
    levels = np.exp(y)
    metrics = {a: scores(levels, np.exp(p), tol=1.0) for a, p in pred.items()}
    grid = _grid(rows, y)
    gm = float(y.mean())
    w, b, mean, std = ridge_fit(np.array([_ff(r, grid, gm, y[i]) for i, r in enumerate(rows)]), y)
    t_codes = list(FLOOR_TYPES)
    return {
        "target": "floors", "n": len(rows), "k_folds": k_folds, "knn_k": knn_k,
        "metrics": metrics,
        "comparison": [
            {"key": "knn", "name": f"k ближайших соседей (k={knn_k})", **metrics["knn"]},
            {"key": "ridge", "name": "Гребневая регрессия (12 признаков)", **metrics["ridge"]},
            {"key": "baseline", "name": "Базовая линия (медиана)", **metrics["baseline"]},
        ],
        "importance": sorted(({"label": FLOOR_LABELS[f], "weight": round(float(w[j]), 3)} for j, f in enumerate(FLOOR_FEATURES)),
                             key=lambda d: -abs(d["weight"])),
        "examples": _examples(rows, levels, np.exp(pred["knn"])),
        # обучающие точки kNN: широта, долгота, площадь, код типа (-1 — не указан), этажность
        "points": [[round(r["lat"], 5), round(r["lon"], 5), round(r["area"]),
                    t_codes.index(t) if (t := type_of(r.get("building"))) else -1, int(r["levels"])] for r in rows],
    }


def _grid(rows: list[dict], y: np.ndarray) -> dict:
    g: dict[str, list] = {}
    for r, v in zip(rows, y):
        c = g.setdefault(cell_of(r["lat"], r["lon"]), [0.0, 0])
        c[0] += float(v)
        c[1] += 1
    return g


def _ff(r: dict, grid: dict, gm: float, own: float | None = None) -> list[float]:
    return floor_features(r["area"], r["compactness"], r["vertices"], r.get("building"), r["lat"], r["lon"], grid, gm, own)


def _examples(rows, truth, pred, n: int = 6) -> list[dict]:
    rng = np.random.default_rng(3)
    idx = rng.choice(len(rows), size=min(n, len(rows)), replace=False)
    return [{"building": rows[i].get("building"), "area": round(rows[i]["area"]), "truth": int(truth[i]),
             "predicted": round(float(pred[i]), 1)} for i in idx]


@lru_cache(maxsize=1)
def load() -> dict | None:
    if not FILE.exists():
        return None
    with gzip.open(FILE, "rt", encoding="utf-8") as fh:
        return json.load(fh)


@lru_cache(maxsize=1)
def _train_arrays():
    m = load()
    if not m:
        return None
    pts = m["points"]
    t_codes = list(FLOOR_TYPES)
    P = np.array([knn_point(la, lo, ar, FLOOR_TYPES[t_codes[t]][0] if t >= 0 else None) for la, lo, ar, t, _ in pts])
    y = np.log(np.array([p[4] for p in pts], dtype=float))
    return P, y, m["knn_k"]


def predict_floors_many(items: list[tuple[float, float, float, str | None]]) -> list[float] | None:
    """items: [(lat, lon, area, building)] → оценка этажности (дробная) для каждого."""
    arr = _train_arrays()
    if arr is None or not items:
        return None
    P, y, k = arr
    X = np.array([knn_point(*it) for it in items])
    return np.exp(knn_regress(P, y, X, k)).tolist()


def predict_floors(lat: float, lon: float, area: float, building: str | None) -> dict | None:
    p = predict_floors_many([(lat, lon, area, building)])
    if not p:
        return None
    m = load()
    return {"floors": max(1, round(p[0])), "raw": round(p[0], 2), "mae": m["metrics"]["knn"]["mae"],
            "within": m["metrics"]["knn"]["within"]}


def summary() -> dict | None:
    """Для страницы «ИИ»: метрики и примеры без обучающих точек."""
    m = load()
    return {k: v for k, v in m.items() if k != "points"} if m else None
