"""Поиск аномалий и ошибок в данных каталога — третья задача ИИ (кроме классификации и кластеризации).

Два независимых детектора:
1. Статистический: расстояние Махаланобиса в пространстве признаков (год, высота, этажность, площадь, широта).
   Оно учитывает связи между признаками: высокое здание с одним этажом необычно, хотя по отдельности
   и высота, и этажность встречаются. Порог — квантиль 0,99 распределения χ² (5 степеней свободы).
2. Правила согласованности: этажность и высота, материал и эпоха, материал и несущая система.

Найденное — не обязательно ошибка (башня Байтерек и правда необычна), а повод проверить запись.
"""
from __future__ import annotations

import numpy as np

from . import ml

DIMS = [("year", "year_missing", "Возраст"), ("log_height", "height_missing", "Высота"),
        ("log_floors", "floors_missing", "Этажность"), ("log_area", "area_missing", "Площадь пятна"), ("abs_lat", None, "Широта")]
CHI2_99 = 15.09   # χ²(5) на уровне 0,99: у нормальных данных дальше порога — 1 объект из 100
MATERIAL_GROUP = {"timber": "mat_wood", "steel": "mat_steel"}
MODERN = {"mat_concrete": ("бетон", 1850), "mat_steel": ("сталь", 1780), "mat_glass": ("стекло (фасад)", 1850)}


def mahalanobis(items: list[dict], shrink: float = 0.15) -> list[dict]:
    """Каждому объекту — d² и вклад признаков. Пропуски заменяются медианой и в расстояние не входят."""
    X = np.array([[it["features"][f] for f, _, _ in DIMS] for it in items], dtype=float)
    X[:, 0] = np.log1p(np.clip(2026 - X[:, 0], 1, None))  # лог. возраста: 100 и 200 лет различаются так же, как 1000 и 2000
    known = np.array([[not (m and it["features"][m]) for _, m, _ in DIMS] for it in items])
    for j in range(X.shape[1]):
        X[~known[:, j], j] = np.median(X[known[:, j], j]) if known[:, j].any() else 0.0
    # устойчивые центр и масштаб: медиана и MAD, чтобы сами выбросы не сдвигали «норму»
    med = np.median(X, axis=0)
    mad = np.median(np.abs(X - med), axis=0) * 1.4826
    sd = X.std(axis=0)
    sd[sd == 0] = 1.0
    mad = np.where(mad == 0, sd, mad)
    Z = (X - med) / mad
    C = np.cov(Z[known.all(axis=1)] if known.all(axis=1).sum() > 10 else Z, rowvar=False)
    C = (1 - shrink) * C + shrink * np.eye(len(DIMS))  # сжатие к единичной — устойчиво при малой выборке
    Ci = np.linalg.inv(C)
    out = []
    for i, it in enumerate(items):
        z = np.where(known[i], Z[i], 0.0)
        d2 = float(z @ Ci @ z)
        contrib = z * (Ci @ z)  # разложение d² по признакам (сумма = d²)
        top = sorted(((DIMS[j][2], float(Z[i, j]), float(contrib[j])) for j in range(len(DIMS)) if known[i, j]),
                     key=lambda t: -t[2])[:2]
        out.append({"slug": it["slug"], "d2": round(d2, 2), "outlier": d2 > CHI2_99,
                    "why": [{"label": lbl, "z": round(zz, 1), "share": round(c / d2, 2) if d2 else 0} for lbl, zz, c in top if c > 0]})
    return out


def rule_checks(it: dict) -> list[dict]:
    f, issues = it["features"], []
    h, fl, yr = it.get("height_m"), it.get("floors"), it.get("year")
    if h and fl:
        per = h / fl
        if per < 2.4:
            issues.append({"code": "floor_height_low", "severity": "error",
                           "text": f"{h:.0f} м на {fl} эт. — {per:.1f} м на этаж: меньше минимальной высоты этажа"})
        elif per > 12 and it.get("building_type") not in ("religious",):
            issues.append({"code": "floor_height_high", "severity": "check",
                           "text": f"{h:.0f} м на {fl} эт. — {per:.0f} м на этаж: для обычного здания много (шпиль, башня или ошибка?)"})
    if yr:
        if yr > 2026:
            issues.append({"code": "year_future", "severity": "error", "text": f"Год постройки {yr} — в будущем"})
        for key, (name, since) in MODERN.items():
            if f.get(key) and yr < since and it.get("structural_system") not in ("masonry_unreinforced", "timber", "adobe"):
                issues.append({"code": "material_era", "severity": "check",
                               "text": f"Материал «{name}» у здания {yr} года — так строят с ≈{since} г. Возможно, это поздняя реконструкция"})
    g = ml.SYSTEM_TO_GROUP.get(it.get("structural_system") or "")
    mats = [k for k in ml.MATERIAL_KEYS if f.get(k)]
    if g in MATERIAL_GROUP and mats and MATERIAL_GROUP[g] not in mats:
        issues.append({"code": "system_material", "severity": "check",
                       "text": f"Несущая система «{ml.GROUPS[g].split(' (')[0].lower()}», но в материалах её нет"})
    return issues


def analyze(items: list[dict], disputes: dict[str, dict] | None = None) -> dict:
    """items: [{slug, name, city, year, height_m, floors, building_type, structural_system, features, photo}].
    disputes: slug → {predicted, p, agree} — где модели вне обучения уверенно не согласны с меткой."""
    stats = {m["slug"]: m for m in mahalanobis(items)}
    rows = []
    for it in items:
        st = stats[it["slug"]]
        issues = rule_checks(it)
        d = (disputes or {}).get(it["slug"])
        if d and d["agree"] >= 2 and d["p"] >= 0.6:
            issues.append({"code": "label_dispute", "severity": "check",
                           "text": f"Модели вне обучения уверенно видят «{ml.GROUPS[d['predicted']].split(' (')[0].lower()}» "
                                   f"(p={d['p']:.2f}, согласны {d['agree'] + 1} из 4) — проверьте несущую систему"})
        if not issues and not st["outlier"]:
            continue
        rows.append({"slug": it["slug"], "name": it["name"], "city": it.get("city"), "year": it.get("year"),
                     "photo": it.get("photo"), "d2": st["d2"], "outlier": st["outlier"], "why": st["why"], "issues": issues,
                     "score": st["d2"] / CHI2_99 + sum(2 if x["severity"] == "error" else 1 for x in issues)})
    rows.sort(key=lambda r: -r["score"])
    d2 = sorted(s["d2"] for s in stats.values())
    return {"n": len(items), "threshold": CHI2_99, "outliers": sum(s["outlier"] for s in stats.values()),
            "with_issues": sum(1 for r in rows if r["issues"]), "items": rows,
            "distribution": [round(v, 2) for v in d2], "dims": [lbl for _, _, lbl in DIMS]}
