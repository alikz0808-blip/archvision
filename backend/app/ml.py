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
import time
from collections import Counter

from .ml_algos import predict_mlp, predict_tree, train_mlp, train_tree, tree_depth, tree_leaves, _leaf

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
# Смешанные системы: при проверке прогноза верна любая из частей конструкции.
ACCEPTED_GROUPS = {"hybrid_masonry_rc": {"masonry", "concrete"}}


def accepted_groups(system: str | None, label: str) -> set[str]:
    return ACCEPTED_GROUPS.get(system or "", {label})


GROUP_TO_SYSTEM = {"masonry": "masonry_unreinforced", "concrete": "rc_frame", "steel": "steel_frame", "timber": "timber"}

MATERIAL_KEYS = {
    "mat_stone": ("камень", "мрамор", "известняк", "гранит", "песчаник", "травертин", "туф", "stone"),
    "mat_brick": ("кирпич", "brick"),
    "mat_concrete": ("бетон", "concrete"),
    "mat_steel": ("сталь", "железо", "чугун", "металл", "steel", "metal"),
    "mat_glass": ("стекло", "glass"),
    "mat_wood": ("дерев", "древесина", "wood", "сосна", "pine", "кедр"),
    "mat_earth": ("сырец", "глина", "саман", "adobe", "адоб"),
}
TYPE_GROUPS = {"religious": ("religious",), "residential": ("residential_multi", "residential_single"),
               "civic": ("public", "office", "commercial", "school", "hospital")}
# Главный материал — первый в списке (так их перечисляют Wikidata и редакторы): «сталь, известняк» у
# Эмпайр-стейт-билдинг — стальной каркас под каменной облицовкой, а не кладка.
MAIN_KEYS = {k: "main_" + k[4:] for k in MATERIAL_KEYS}
FEATURES = (["year", "year_missing", "log_height", "height_missing", "log_floors", "floors_missing", "log_area",
             "area_missing", "abs_lat"] + list(MATERIAL_KEYS) + list(MAIN_KEYS.values()) + [f"type_{t}" for t in TYPE_GROUPS])
FEATURE_LABELS = {
    "year": "Год постройки", "year_missing": "Год неизвестен", "log_height": "Высота (лог.)",
    "height_missing": "Высота неизвестна", "log_floors": "Этажность (лог.)", "floors_missing": "Этажность неизвестна",
    "log_area": "Площадь пятна (лог.)", "area_missing": "Площадь неизвестна", "abs_lat": "Широта (|°|)",
    "mat_stone": "Материал: камень", "mat_brick": "Материал: кирпич", "mat_concrete": "Материал: бетон",
    "mat_steel": "Материал: сталь", "mat_glass": "Материал: стекло", "mat_wood": "Материал: дерево",
    "mat_earth": "Материал: глина", "type_religious": "Тип: культовое", "type_residential": "Тип: жилое",
    "type_civic": "Тип: общественное",
    "main_stone": "Главный материал: камень", "main_brick": "Главный материал: кирпич",
    "main_concrete": "Главный материал: бетон", "main_steel": "Главный материал: сталь",
    "main_glass": "Главный материал: стекло", "main_wood": "Главный материал: дерево",
    "main_earth": "Главный материал: глина",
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
    first = (list(materials or []) or [""])[0].lower()
    for k, words in MATERIAL_KEYS.items():
        f[k] = 1.0 if any(w in mats for w in words) else 0.0
        f[MAIN_KEYS[k]] = 1.0 if any(w in first for w in words) else 0.0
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
    n = len(samples)
    oof_p: dict[str, list] = {a: [None] * n for a in ("logreg", "knn", "tree", "mlp")}
    oof_base = [None] * n
    timing = Counter()
    for f in range(k_folds):
        tr = [i for i in range(n) if folds[i] != f]
        te = [i for i in range(n) if folds[i] == f]
        mean, std = standardize_fit([X[i] for i in tr])
        Xtr = [standardize(X[i], mean, std) for i in tr]
        ytr = [y[i] for i in tr]
        t0 = time.perf_counter(); lr = train_logreg(Xtr, ytr, classes); timing["logreg"] += time.perf_counter() - t0  # noqa: E702
        t0 = time.perf_counter(); tree = train_tree([X[i] for i in tr], ytr, classes); timing["tree"] += time.perf_counter() - t0  # noqa: E702
        t0 = time.perf_counter(); mlp = train_mlp(Xtr, ytr, classes); timing["mlp"] += time.perf_counter() - t0  # noqa: E702
        majority = Counter(ytr).most_common(1)[0][0]
        for i in te:
            xs = standardize(X[i], mean, std)
            oof_p["logreg"][i] = predict_logreg(lr, xs)
            t0 = time.perf_counter(); oof_p["knn"][i] = predict_knn(Xtr, ytr, classes, xs, knn_k); timing["knn"] += time.perf_counter() - t0  # noqa: E702
            oof_p["tree"][i] = predict_tree(tree, classes, X[i])
            oof_p["mlp"][i] = predict_mlp(mlp, xs)
            oof_base[i] = majority
    argmax = lambda p: classes[max(range(len(p)), key=p.__getitem__)]  # noqa: E731
    for a, ps in oof_p.items():
        preds[a] = [argmax(p) for p in ps]
    preds["baseline"] = oof_base
    for i, s in enumerate(samples):
        oof[s["slug"]] = {"label": y[i], **{a: preds[a][i] for a in oof_p},
                          **{f"{a}_p": round(max(oof_p[a][i]), 3) for a in oof_p}}

    # финальная модель — на всех данных
    mean, std = standardize_fit(X)
    Xs = [standardize(x, mean, std) for x in X]
    final = train_logreg(Xs, y, classes)
    train_acc = sum(1 for x, t in zip(Xs, y) if argmax(predict_logreg(final, x)) == t) / len(y)
    final_tree = train_tree(X, y, classes)
    final_mlp = train_mlp(Xs, y, classes)
    train_acc_tree = sum(1 for x, t in zip(X, y) if argmax(predict_tree(final_tree, classes, x)) == t) / len(y)
    train_acc_mlp = sum(1 for x, t in zip(Xs, y) if argmax(predict_mlp(final_mlp, x)) == t) / len(y)
    train_acc_knn = 1.0  # kNN «помнит» все обучающие объекты: на них он почти всегда прав
    scores = {a: metrics_of(y, preds[a], classes) for a in ("logreg", "knn", "tree", "mlp", "baseline")}
    comparison = [
        {"key": "logreg", "name": "Логистическая регрессия", "accuracy": scores["logreg"]["accuracy"], "macro_f1": scores["logreg"]["macro_f1"],
         "train_accuracy": round(train_acc, 3), "cv_seconds": round(timing["logreg"], 2), "interpretable": "веса признаков"},
        {"key": "knn", "name": f"k ближайших соседей (k={knn_k})", "accuracy": scores["knn"]["accuracy"], "macro_f1": scores["knn"]["macro_f1"],
         "train_accuracy": train_acc_knn, "cv_seconds": round(timing["knn"], 2), "interpretable": "показывает соседей"},
        {"key": "tree", "name": "Дерево решений (глубина ≤ 4)", "accuracy": scores["tree"]["accuracy"], "macro_f1": scores["tree"]["macro_f1"],
         "train_accuracy": round(train_acc_tree, 3), "cv_seconds": round(timing["tree"], 2), "interpretable": "правила «если — то»"},
        {"key": "mlp", "name": f"Нейросеть ({len(FEATURES)}→{final_mlp['hidden']}→{len(classes)})", "accuracy": scores["mlp"]["accuracy"],
         "macro_f1": scores["mlp"]["macro_f1"], "train_accuracy": round(train_acc_mlp, 3), "cv_seconds": round(timing["mlp"], 2),
         "interpretable": "почти нет («чёрный ящик»)"},
        {"key": "baseline", "name": "Базовая линия (самый частый класс)", "accuracy": scores["baseline"]["accuracy"],
         "macro_f1": scores["baseline"]["macro_f1"], "train_accuracy": None, "cv_seconds": 0.0, "interpretable": "—"},
    ]
    importance = sorted(((FEATURES[j], round(sum(abs(final["W"][k][j]) for k in range(len(classes))) / len(classes), 3))
                         for j in range(len(FEATURES))), key=lambda t: -t[1])
    metrics = {
        "classes": classes, "class_labels": {c: GROUPS[c] for c in classes}, "k_folds": k_folds,
        "class_counts": dict(Counter(y)),
        **scores, "comparison": comparison,
        "tree_structure": describe_tree(final_tree, classes), "tree_depth": tree_depth(final_tree),
        "tree_leaves": tree_leaves(final_tree), "mlp_loss_history": final_mlp["history"], "mlp_hidden": final_mlp["hidden"],
        "train_accuracy_logreg": round(train_acc, 3), "loss_history": final["history"],
        "importance": [{"feature": f, "label": FEATURE_LABELS[f], "weight": w} for f, w in importance],
        "weights": {c: {FEATURES[j]: round(final["W"][k][j], 3) for j in range(len(FEATURES))} for k, c in enumerate(classes)},
        "oof": oof,
    }
    params = {"mean": mean, "std": std, "W": final["W"], "b": final["b"], "classes": classes,
              "train_X": Xs, "train_y": y, "train_slugs": [s["slug"] for s in samples], "knn_k": knn_k,
              "tree": final_tree, "mlp": final_mlp}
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
        **_other_algos(params, vec(features), x),
    }


DOMAIN_NOTE = ("Модель обучена на памятниках мировой архитектуры, где деревянные здания — небольшие храмы Японии, Китая "
               "и Норвегии. Поэтому любое небольшое здание без данных она склонна считать деревянным. В Алматы деревянное "
               "строительство редкое, и класс «дерево» назначается только если материал «дерево» указан в данных.")


def domain_adjust(probs: list[float], classes: list[str], features: dict) -> tuple[list[float], bool]:
    """Перенос модели с каталога памятников на рядовую застройку (сдвиг распределения):
    без признака «дерево» вероятность класса timber обнуляется, остальные нормируются заново."""
    if "timber" not in classes or features.get("mat_wood"):
        return probs, False
    j = classes.index("timber")
    rest = sum(p for i, p in enumerate(probs) if i != j) or 1.0
    adj = [0.0 if i == j else p / rest for i, p in enumerate(probs)]
    return adj, probs[j] == max(probs)


def predict_for_city(params: dict, features: dict) -> dict:
    """Прогноз для рядового здания города (атлас, оценка по клику) — с поправкой domain_adjust."""
    p = predict(params, features)
    classes = params["classes"]
    adj, changed = domain_adjust([p["probabilities"][c] for c in classes], classes, features)
    best = max(range(len(classes)), key=adj.__getitem__)
    p.update(group=classes[best], label=GROUPS[classes[best]], probability=round(adj[best], 3),
             probabilities={c: round(v, 3) for c, v in zip(classes, adj)}, structural_system=GROUP_TO_SYSTEM[classes[best]],
             domain_adjusted=changed)
    return p


def _other_algos(params: dict, raw: list[float], xs: list[float]) -> dict:
    classes = params["classes"]
    out = {}
    if "tree" in params:
        p = predict_tree(params["tree"], classes, raw)
        _, path = _leaf(params["tree"], raw)
        out["tree_probabilities"] = {c: round(v, 3) for c, v in zip(classes, p)}
        out["tree_group"] = classes[max(range(len(classes)), key=p.__getitem__)]
        out["tree_path"] = [rule_text(j, t, left) for j, t, left in path]
    if "mlp" in params:
        p = predict_mlp(params["mlp"], xs)
        out["mlp_probabilities"] = {c: round(v, 3) for c, v in zip(classes, p)}
        out["mlp_group"] = classes[max(range(len(classes)), key=p.__getitem__)]
    return out


def rule_text(j: int, t: float, left: bool) -> str:
    """Порог дерева в человеческих единицах: метры вместо логарифмов, «есть/нет» вместо 0/1."""
    f = FEATURES[j]
    label = FEATURE_LABELS[f]
    if f.startswith(("mat_", "type_")):
        return f"{label} — {'нет' if left else 'да'}"
    if f.endswith("_missing"):
        return f"{label.replace(' неизвестен', '').replace(' неизвестна', '')} — {'известно' if left else 'неизвестно'}"
    if f == "year":
        return f"Год постройки {'≤' if left else '>'} {round(t)}"
    if f == "abs_lat":
        return f"Широта {'≤' if left else '>'} {t:.1f}°"
    units = {"log_height": ("Высота", "м"), "log_floors": ("Этажность", "эт."), "log_area": ("Площадь пятна", "м²")}
    name, unit = units.get(f, (label, ""))
    return f"{name} {'≤' if left else '>'} {math.expm1(t):,.0f} {unit}".replace(",", " ")


def describe_tree(tree: dict, classes: list[str]) -> dict:
    """Дерево для отрисовки: условие в узле, распределение классов, итог листа."""
    node = {"n": tree["n"], "gini": tree["gini"], "counts": tree["counts"],
            "majority": max(classes, key=lambda c: tree["counts"][c])}
    if "feature" in tree:
        f = FEATURES[tree["feature"]]
        if f.startswith(("mat_", "type_")):  # бинарный признак: левая ветка — «нет»
            node["question"], node["left_label"], node["right_label"] = f"{FEATURE_LABELS[f]}?", "нет", "да"
        elif f.endswith("_missing"):
            name = FEATURE_LABELS[f].replace(" неизвестен", "").replace(" неизвестна", "")
            node["question"], node["left_label"], node["right_label"] = f"{name} известна?", "да", "нет"
        else:
            node["question"], node["left_label"], node["right_label"] = rule_text(tree["feature"], tree["threshold"], True) + "?", "да", "нет"
        node["left"] = describe_tree(tree["left"], classes)
        node["right"] = describe_tree(tree["right"], classes)
    return node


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


# ---------------- активное обучение ----------------
def entropy(probs: dict[str, float]) -> float:
    """Нормированная энтропия: 0 — модель уверена, 1 — все классы равновероятны."""
    ps = [p for p in probs.values() if p > 0]
    return -sum(p * math.log(p) for p in ps) / math.log(len(probs)) if len(probs) > 1 else 0.0


def learning_curve(samples: list[dict], sizes: list[int], k_folds: int = 4, repeats: int = 5) -> list[dict]:
    """Кривая обучения, усреднённая по нескольким случайным подвыборкам (на маленьких данных одна выборка слишком шумная)."""
    runs = [_learning_curve_once(samples, sizes, k_folds, seed) for seed in range(repeats)]
    out = []
    for i, pt in enumerate(runs[0]):
        out.append({"n": pt["n"], **{k: round(sum(r[i][k] for r in runs) / len(runs), 3) for k in ("logreg", "knn", "baseline")},
                    "logreg_min": min(r[i]["logreg"] for r in runs), "logreg_max": max(r[i]["logreg"] for r in runs)})
    return out


def _learning_curve_once(samples: list[dict], sizes: list[int], k_folds: int, seed: int) -> list[dict]:
    """Точность регрессии и kNN на кросс-валидации при разном объёме обучающих данных.
    Подвыборки вложенные: каждая следующая содержит предыдущую — так кривая честнее."""
    import random
    rnd = random.Random(seed)
    by_class: dict[str, list[int]] = {}
    for i, s in enumerate(samples):
        by_class.setdefault(s["label"], []).append(i)
    for idx in by_class.values():
        rnd.shuffle(idx)
    out = []
    total = len(samples)
    for m in sizes:
        frac = m / total
        # стратифицированная подвыборка: доли типов конструкций те же, что во всём каталоге (минимум 2 на класс)
        sub = [samples[i] for idx in by_class.values() for i in idx[:max(2, math.ceil(len(idx) * frac))]]
        m = len(sub)
        y = [s["label"] for s in sub]
        counts = Counter(y)
        classes = [c for c in GROUPS if c in counts]
        kf = max(2, min(k_folds, min(counts.values())))
        if len(classes) < 2 or min(counts.values()) < 2:
            continue
        X = [vec(s["features"]) for s in sub]
        folds = stratified_folds(y, kf)
        hits_lr = hits_knn = 0
        for f in range(kf):
            tr = [i for i in range(m) if folds[i] != f]
            te = [i for i in range(m) if folds[i] == f]
            mean, std = standardize_fit([X[i] for i in tr])
            Xtr = [standardize(X[i], mean, std) for i in tr]
            ytr = [y[i] for i in tr]
            lr = train_logreg(Xtr, ytr, classes, epochs=250)
            for i in te:
                xs = standardize(X[i], mean, std)
                p = predict_logreg(lr, xs)
                hits_lr += classes[max(range(len(p)), key=p.__getitem__)] == y[i]
                q = predict_knn(Xtr, ytr, classes, xs)
                hits_knn += classes[max(range(len(q)), key=q.__getitem__)] == y[i]
        out.append({"n": m, "logreg": round(hits_lr / m, 3), "knn": round(hits_knn / m, 3),
                    "baseline": round(counts.most_common(1)[0][1] / m, 3)})
    return out
