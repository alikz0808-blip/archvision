"""Обучение без учителя: кластеризация k-средних и метод главных компонент (PCA) — с нуля.

Здесь модель НЕ видит меток (кладка/бетон/сталь/дерево). Она получает только признаки зданий
и сама ищет группы похожих объектов. Потом мы сравниваем найденные группы с настоящими типами
конструкций: если они совпадают, значит признаки действительно несут эту информацию.
"""
from __future__ import annotations

from collections import Counter

import numpy as np

from .ml import FEATURE_LABELS, FEATURES, GROUPS


def standardize(X: np.ndarray) -> np.ndarray:
    mean = X.mean(axis=0)
    std = X.std(axis=0)
    std[std == 0] = 1.0
    return (X - mean) / std


def pca(Xs: np.ndarray, k: int = 2) -> tuple[np.ndarray, np.ndarray, list[float]]:
    """PCA через собственные векторы ковариационной матрицы. Возвращает координаты, компоненты, долю дисперсии."""
    C = np.cov(Xs, rowvar=False)
    vals, vecs = np.linalg.eigh(C)              # симметричная матрица → вещественные собственные значения
    order = np.argsort(vals)[::-1]
    vals, vecs = vals[order], vecs[:, order]
    for i in range(k):                            # знак собственного вектора произволен — фиксируем для стабильной картинки
        if vecs[np.argmax(np.abs(vecs[:, i])), i] < 0:
            vecs[:, i] *= -1
    coords = Xs @ vecs[:, :k]
    explained = (vals[:k] / vals.sum()).tolist()
    return coords, vecs[:, :k], explained


def kmeans(Xs: np.ndarray, k: int, seed: int = 11, iters: int = 100) -> tuple[np.ndarray, np.ndarray, float]:
    """k-средних с инициализацией k-means++. Возвращает метки, центры и инерцию (сумму квадратов расстояний)."""
    rng = np.random.default_rng(seed)
    n = len(Xs)
    centers = [Xs[rng.integers(n)]]
    for _ in range(1, k):                         # k-means++: новый центр выбирается тем вероятнее, чем дальше точка
        d2 = np.min([((Xs - c) ** 2).sum(axis=1) for c in centers], axis=0)
        centers.append(Xs[rng.choice(n, p=d2 / d2.sum())])
    C = np.array(centers)
    labels = np.zeros(n, dtype=int)
    for _ in range(iters):
        dist = ((Xs[:, None, :] - C[None, :, :]) ** 2).sum(axis=2)   # шаг E: ближайший центр
        new = dist.argmin(axis=1)
        if _ and (new == labels).all():
            break
        labels = new
        for j in range(k):                        # шаг M: центр = среднее своих точек
            if (labels == j).any():
                C[j] = Xs[labels == j].mean(axis=0)
    inertia = float(((Xs - C[labels]) ** 2).sum())
    return labels, C, inertia


def silhouette(Xs: np.ndarray, labels: np.ndarray) -> float:
    """Средний силуэт: насколько объект ближе к своему кластеру (a), чем к ближайшему чужому (b)."""
    D = np.sqrt(((Xs[:, None, :] - Xs[None, :, :]) ** 2).sum(axis=2))
    ks = np.unique(labels)
    if len(ks) < 2:
        return 0.0
    s = []
    for i in range(len(Xs)):
        own = labels == labels[i]
        if own.sum() <= 1:
            s.append(0.0)
            continue
        a = D[i, own].sum() / (own.sum() - 1)
        b = min(D[i, labels == j].mean() for j in ks if j != labels[i])
        s.append((b - a) / max(a, b))
    return float(np.mean(s))


def purity(labels: np.ndarray, truth: list[str | None]) -> float:
    """Доля объектов, чей тип совпадает с самым частым типом их кластера (только размеченные)."""
    hits = total = 0
    for c in np.unique(labels):
        t = [truth[i] for i in range(len(truth)) if labels[i] == c and truth[i]]
        if t:
            hits += Counter(t).most_common(1)[0][1]
            total += len(t)
    return hits / total if total else 0.0


CONTINUOUS = {"year": "year_missing", "log_height": "height_missing", "log_floors": "floors_missing",
              "log_area": "area_missing", "abs_lat": None}
USED = [f for f in FEATURES if not f.endswith("_missing")]


def prepare(items: list[dict]) -> np.ndarray:
    """Признаки для кластеризации. Пропуски — медианой; непрерывные — стандартизация с обрезкой до ±3σ
    (иначе единичные выбросы забирают целый кластер); признаки «да/нет» остаются 0/1."""
    cols = []
    for f in USED:
        v = np.array([it["features"][f] for it in items], dtype=float)
        if f in CONTINUOUS:
            miss = CONTINUOUS[f]
            known = np.array([not (miss and it["features"][miss]) for it in items])
            if known.any():
                v[~known] = np.median(v[known])
            sd = v.std() or 1.0
            v = np.clip((v - v.mean()) / sd, -3, 3)
        cols.append(v)
    return np.column_stack(cols)


def analyze(items: list[dict], k: int | None = None, k_range=range(2, 8)) -> dict:
    """items: [{"slug","name","features","group"|None,"year","photo","city"}]."""
    Xs = prepare(items)
    coords, comps, explained = pca(Xs, 2)
    truth = [it.get("group") for it in items]

    curve = []
    for kk in k_range:
        if kk >= len(items):
            break
        lab, _, inertia = kmeans(Xs, kk)
        curve.append({"k": kk, "inertia": round(inertia, 2), "silhouette": round(silhouette(Xs, lab), 3),
                      "purity": round(purity(lab, truth), 3)})
    best_k = max(curve, key=lambda c: c["silhouette"])["k"] if curve else 2
    default_k = min(len(GROUPS), max(c["k"] for c in curve)) if curve else 2  # по числу типов конструкций — удобно сравнивать
    k = k if k and any(c["k"] == k for c in curve) else default_k
    labels, centers, inertia = kmeans(Xs, k)

    clusters = []
    for c in range(k):
        idx = np.where(labels == c)[0]
        if not len(idx):
            continue
        groups = Counter(truth[i] for i in idx if truth[i])
        # чем кластер отличается от среднего: признаки с наибольшим отклонением центра (в стандартных отклонениях)
        mean_all = Xs.mean(axis=0)
        diff = sorted(((USED[j], float(centers[c][j] - mean_all[j])) for j in range(len(USED))), key=lambda t: -abs(t[1]))[:4]
        years = [items[i]["year"] for i in idx if items[i]["year"] is not None]
        clusters.append({
            "id": int(c), "size": int(len(idx)),
            "dominant": groups.most_common(1)[0][0] if groups else None,
            "composition": {g: groups.get(g, 0) for g in GROUPS},
            "median_year": int(np.median(years)) if years else None,
            "traits": [{"feature": f, "label": FEATURE_LABELS[f], "z": round(v, 2)} for f, v in diff],
            "members": [items[i]["name"] for i in idx][:8],
        })
    loadings = [sorted(((FEATURE_LABELS[USED[j]], round(float(comps[j, i]), 3)) for j in range(len(USED))),
                       key=lambda t: -abs(t[1]))[:5] for i in range(2)]
    return {
        "k": k, "best_k": best_k, "default_k": default_k, "curve": curve, "explained": [round(e, 3) for e in explained],
        "silhouette": next(c["silhouette"] for c in curve if c["k"] == k),
        "purity": next(c["purity"] for c in curve if c["k"] == k),
        "loadings": [[{"label": l, "weight": w} for l, w in comp] for comp in loadings],
        "clusters": clusters,
        "points": [{"slug": it["slug"], "name": it["name"], "city": it.get("city"), "year": it.get("year"),
                    "photo": it.get("photo"), "group": truth[i], "cluster": int(labels[i]),
                    "x": round(float(coords[i, 0]), 3), "y": round(float(coords[i, 1]), 3)} for i, it in enumerate(items)],
    }
