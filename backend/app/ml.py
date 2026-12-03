"""Обучаемая модель ArchVision AI — реализована с нуля, без ML-библиотек (для курса «Основы ИИ»).

Задача: по признакам здания (год, высота, этажность, площадь пятна, материалы, тип, широта)
предсказать группу несущей системы: кладка / бетон / сталь / дерево.

Алгоритмы:
- многоклассовая логистическая регрессия (softmax) с L2-регуляризацией, обучение градиентным спуском;
- k ближайших соседей (kNN) с весами 1/расстояние — он же используется для «похожих зданий»;
- базовая линия: всегда самый частый класс (с ней сравниваем, чтобы понять, учится ли модель вообще).
Оценка: стратифицированная k-блочная кросс-валидация — каждый объект предсказывается моделью,
которая его не видела при обучении. Это честнее одной случайной выборки на маленьких данных.
"""
from __future__ import annotations

import math
from collections import Counter

GROUPS = {
    "masonry": "Кладка (камень, кирпич, глина)",
    "concrete": "Бетон и железобетон",
    "steel": "Сталь и металл",
    "timber": "Дерево",
}
SYSTEM_TO_GROUP = {
    "masonry_unreinforced": "masonry", "masonry_confined": "masonry", "adobe": "masonry",
    "rc_frame": "concrete", "rc_wall": "concrete", "rc_shell": "concrete", "precast_panel": "concrete",
    "hybrid_masonry_rc": "concrete", "steel_frame": "steel", "timber": "timber",
}
GROUP_TO_SYSTEM = {"masonry": "masonry_unreinforced", "concrete": "rc_frame", "steel": "steel_frame", "timber": "timber"}

MATERIAL_KEYS = {
    "mat_stone": ("камень", "мрамор", "известняк", "гранит", "песчаник", "stone"),
    "mat_brick": ("кирпич", "brick"),
    "mat_concrete": ("бетон", "concrete"),
    "mat_steel": ("сталь", "железо", "чугун", "металл", "steel", "metal"),
    "mat_glass": ("стекло", "glass"),
    "mat_wood": ("дерев", "древесина", "wood"),
    "mat_earth": ("сырец", "глина", "саман", "adobe"),
}
TYPE_GROUPS = {"religious": ("religious",), "residential": ("residential_multi", "residential_single"),
               "civic": ("public", "office", "commercial", "school", "hospital")}
FEATURES = (["year", "year_missing", "log_height", "height_missing", "log_floors", "floors_missing", "log_area",
             "area_missing", "abs_lat"] + list(MATERIAL_KEYS) + [f"type_{t}" for t in TYPE_GROUPS])
FEATURE_LABELS = {
    "year": "Год постройки", "year_missing": "Год неизвестен", "log_height": "Высота (лог.)",
    "height_missing": "Высота неизвестна", "log_floors": "Этажность (лог.)", "floors_missing": "Этажность неизвестна",
    "log_area": "Площадь пятна (лог.)", "area_missing": "Площадь неизвестна", "abs_lat": "Широта (|°|)",
    "mat_stone": "Материал: камень", "mat_brick": "Материал: кирпич", "mat_concrete": "Материал: бетон",
    "mat_steel": "Материал: сталь", "mat_glass": "Материал: стекло", "mat_wood": "Материал: дерево",
    "mat_earth": "Материал: глина", "type_religious": "Тип: культовое", "type_residential": "Тип: жилое",
    "type_civic": "Тип: общественное",
}


# ---------------- признаки ----------------
def featurize(year=None, height_m=None, floors=None, area_m2=None, materials=(), building_type=None, lat=None) -> dict:
    mats = " ".join(materials or []).lower()
    f = {
        "year": float(year) if year else 1900.0, "year_missing": 0.0 if year else 1.0,
        "log_height": math.log1p(height_m) if height_m else 0.0, "height_missing": 0.0 if height_m else 1.0,
        "log_floors": math.log1p(floors) if floors else 0.0, "floors_missing": 0.0 if floors else 1.0,
        "log_area": math.log1p(area_m2) if area_m2 else 0.0, "area_missing": 0.0 if area_m2 else 1.0,
        "abs_lat": abs(lat) if lat is not None else 40.0,
    }
    for k, words in MATERIAL_KEYS.items():
        f[k] = 1.0 if any(w in mats for w in words) else 0.0
    for t, vals in TYPE_GROUPS.items():
        f[f"type_{t}"] = 1.0 if building_type in vals else 0.0
    return f


def vec(f: dict) -> list[float]:
    return [f[k] for k in FEATURES]


def standardize_fit(X: list[list[float]]) -> tuple[list[float], list[float]]:
    n, d = len(X), len(X[0])
    mean = [sum(r[j] for r in X) / n for j in range(d)]
    std = [math.sqrt(sum((r[j] - mean[j]) ** 2 for r in X) / n) or 1.0 for j in range(d)]
    return mean, std


def standardize(x: list[float], mean, std) -> list[float]:
    return [(v - m) / s for v, m, s in zip(x, mean, std)]


# ---------------- логистическая регрессия (softmax) ----------------
def softmax(z: list[float]) -> list[float]:
    m = max(z)
    e = [math.exp(v - m) for v in z]
    s = sum(e)
    return [v / s for v in e]


def train_logreg(X, y, classes, lr=0.3, epochs=500, l2=0.02) -> dict:
    """Полный градиентный спуск по кросс-энтропии. X уже стандартизован."""
    d, K, n = len(X[0]), len(classes), len(X)
    W = [[0.0] * d for _ in range(K)]
    b = [0.0] * K
    idx = {c: i for i, c in enumerate(classes)}
    loss = 0.0
    history = []
    for ep in range(epochs):
        gW = [[0.0] * d for _ in range(K)]
        gb = [0.0] * K
        loss = 0.0
        for x, t in zip(X, y):
            p = softmax([sum(w * v for w, v in zip(W[k], x)) + b[k] for k in range(K)])
            ti = idx[t]
            loss -= math.log(max(p[ti], 1e-12))
            for k in range(K):
                g = p[k] - (1.0 if k == ti else 0.0)
                gb[k] += g
                row = gW[k]
                for j, v in enumerate(x):
                    row[j] += g * v
        for k in range(K):
            b[k] -= lr * gb[k] / n
            for j in range(d):
                W[k][j] -= lr * (gW[k][j] / n + l2 * W[k][j])
        if ep % 100 == 0 or ep == epochs - 1:
            history.append({"epoch": ep, "loss": round(loss / n, 4)})
    return {"W": W, "b": b, "classes": classes, "history": history}


def predict_logreg(m: dict, x: list[float]) -> list[float]:
    return softmax([sum(w * v for w, v in zip(m["W"][k], x)) + m["b"][k] for k in range(len(m["classes"]))])


# ---------------- k ближайших соседей ----------------
def predict_knn(Xtr, ytr, classes, x, k=5) -> list[float]:
    dists = sorted((math.dist(x, xi), yi) for xi, yi in zip(Xtr, ytr))[:k]
    score = Counter()
    for d, yi in dists:
        score[yi] += 1.0 / (d + 1e-3)
    total = sum(score.values())
    return [score[c] / total for c in classes]


# ---------------- оценка ----------------
def stratified_folds(y: list[str], k: int) -> list[int]:
    """Номер блока для каждого объекта: классы раскладываются по блокам по кругу (детерминированно)."""
    fold = [0] * len(y)
    counters = Counter()
    for i, t in enumerate(y):
        fold[i] = counters[t] % k
        counters[t] += 1
    return fold


def metrics_of(y_true, y_pred, classes) -> dict:
    cm = [[sum(1 for t, p in zip(y_true, y_pred) if t == a and p == b) for b in classes] for a in classes]
    per = {}
    for i, c in enumerate(classes):
        tp = cm[i][i]
        fp = sum(cm[r][i] for r in range(len(classes))) - tp
        fn = sum(cm[i]) - tp
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        per[c] = {"precision": round(prec, 3), "recall": round(rec, 3), "f1": round(f1, 3), "support": sum(cm[i])}
    acc = sum(cm[i][i] for i in range(len(classes))) / max(1, len(y_true))
    return {"accuracy": round(acc, 3), "macro_f1": round(sum(p["f1"] for p in per.values()) / len(classes), 3),
            "confusion": cm, "per_class": per}


def train(samples: list[dict], k_folds: int = 5, knn_k: int = 5) -> dict:
    """samples: [{"slug", "features": dict, "label": group}] → параметры моделей и метрики."""
    classes = [c for c in GROUPS if any(s["label"] == c for s in samples)]
    X = [vec(s["features"]) for s in samples]
    y = [s["label"] for s in samples]
    k_folds = max(2, min(k_folds, min(Counter(y).values()) if y else 2))
    folds = stratified_folds(y, k_folds)

    oof = {}
    preds: dict[str, list] = {}
    oof_lr = [None] * len(samples)
    oof_knn = [None] * len(samples)
    oof_base = [None] * len(samples)
    for f in range(k_folds):
        tr = [i for i in range(len(samples)) if folds[i] != f]
        te = [i for i in range(len(samples)) if folds[i] == f]
        mean, std = standardize_fit([X[i] for i in tr])
        Xtr = [standardize(X[i], mean, std) for i in tr]
        ytr = [y[i] for i in tr]
        lr = train_logreg(Xtr, ytr, classes)
        majority = Counter(ytr).most_common(1)[0][0]
        for i in te:
            xs = standardize(X[i], mean, std)
            oof_lr[i] = predict_logreg(lr, xs)
            oof_knn[i] = predict_knn(Xtr, ytr, classes, xs, knn_k)
            oof_base[i] = majority
    argmax = lambda p: classes[max(range(len(p)), key=p.__getitem__)]  # noqa: E731
    preds["logreg"] = [argmax(p) for p in oof_lr]
    preds["knn"] = [argmax(p) for p in oof_knn]
    preds["baseline"] = oof_base
    for i, s in enumerate(samples):
        oof[s["slug"]] = {"label": y[i], "logreg": preds["logreg"][i], "logreg_p": round(max(oof_lr[i]), 3),
                          "knn": preds["knn"][i], "knn_p": round(max(oof_knn[i]), 3)}

    # финальная модель — на всех данных
    mean, std = standardize_fit(X)
    Xs = [standardize(x, mean, std) for x in X]
    final = train_logreg(Xs, y, classes)
    train_acc = sum(1 for x, t in zip(Xs, y) if argmax(predict_logreg(final, x)) == t) / len(y)
    importance = sorted(((FEATURES[j], round(sum(abs(final["W"][k][j]) for k in range(len(classes))) / len(classes), 3))
                         for j in range(len(FEATURES))), key=lambda t: -t[1])
    metrics = {
        "classes": classes, "class_labels": {c: GROUPS[c] for c in classes}, "k_folds": k_folds,
        "class_counts": dict(Counter(y)),
        "logreg": metrics_of(y, preds["logreg"], classes), "knn": metrics_of(y, preds["knn"], classes),
        "baseline": metrics_of(y, preds["baseline"], classes),
        "train_accuracy_logreg": round(train_acc, 3), "loss_history": final["history"],
        "importance": [{"feature": f, "label": FEATURE_LABELS[f], "weight": w} for f, w in importance],
        "weights": {c: {FEATURES[j]: round(final["W"][k][j], 3) for j in range(len(FEATURES))} for k, c in enumerate(classes)},
        "oof": oof,
    }
    params = {"mean": mean, "std": std, "W": final["W"], "b": final["b"], "classes": classes,
              "train_X": Xs, "train_y": y, "train_slugs": [s["slug"] for s in samples], "knn_k": knn_k}
    return {"params": params, "metrics": metrics}


def predict(params: dict, features: dict) -> dict:
    x = standardize(vec(features), params["mean"], params["std"])
    classes = params["classes"]
    p_lr = predict_logreg(params, x)
    p_knn = predict_knn(params["train_X"], params["train_y"], classes, x, params.get("knn_k", 5))
    best = max(range(len(classes)), key=p_lr.__getitem__)
    contrib = sorted(((FEATURES[j], params["W"][best][j] * x[j]) for j in range(len(FEATURES))), key=lambda t: -abs(t[1]))
    return {
        "group": classes[best], "label": GROUPS[classes[best]], "probability": round(p_lr[best], 3),
        "probabilities": {c: round(p, 3) for c, p in zip(classes, p_lr)},
        "knn_probabilities": {c: round(p, 3) for c, p in zip(classes, p_knn)},
        "knn_group": classes[max(range(len(classes)), key=p_knn.__getitem__)],
        "contributions": [{"feature": f, "label": FEATURE_LABELS[f], "value": round(v, 3)} for f, v in contrib[:6]],
        "structural_system": GROUP_TO_SYSTEM[classes[best]],
    }


def similar(params: dict, features: dict, exclude: str | None = None, k: int = 4) -> list[dict]:
    """Похожие здания: косинусная близость в стандартизованном пространстве признаков модели."""
    x = standardize(vec(features), params["mean"], params["std"])
    nx = math.sqrt(sum(v * v for v in x)) or 1.0
    out = []
    for slug, xi, yi in zip(params["train_slugs"], params["train_X"], params["train_y"]):
        if slug == exclude:
            continue
        ni = math.sqrt(sum(v * v for v in xi)) or 1.0
        out.append((sum(a * b for a, b in zip(x, xi)) / (nx * ni), slug, yi))
    out.sort(reverse=True)
    return [{"slug": s, "similarity": round(max(0.0, c), 3), "group": g} for c, s, g in out[:k]]
