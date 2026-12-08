"""M5 Сейсмический скрининг: опасность площадки × класс уязвимости (EMS-98) + модификаторы.

Результат — предварительный аналитический скрининг, не заключение. Статус в БД всегда 'screening'.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..fusion import FusedClaim
from ..vocab import ATTRIBUTES
from .base import ev
from .m2_geo import _dist_m

# Упрощённое соответствие типов конструкций наиболее вероятному классу уязвимости EMS-98
# (A — наиболее уязвимые … F — наименее). Без подтверждённых антисейсмических мер берём базовый класс.
EMS98_BASE = {
    "adobe": "A", "masonry_unreinforced": "B", "masonry_confined": "C", "timber": "D",
    "precast_panel": "C", "rc_frame": "C", "rc_wall": "D", "steel_frame": "D",
    "hybrid_masonry_rc": "C", "rc_shell": "C",
}
PRE_CODE_SENSITIVE = {"adobe", "masonry_unreinforced", "masonry_confined", "hybrid_masonry_rc", "rc_frame",
                      "precast_panel", "rc_shell"}
VULN_INDEX ={"A": 4, "B": 3, "C": 2, "D": 1, "E": 0, "F": -1}
CLASSES = "ABCDEF"
TIERS = ["low", "moderate", "elevated", "high"]
TIER_LABELS = {"low": "Низкий", "moderate": "Умеренный", "elevated": "Повышенный", "high": "Высокий",
               "insufficient_data": "Недостаточно данных"}
MIN_VULN_CONF = 0.5


@dataclass
class Screening:
    hazard: dict
    vulnerability_class: str | None
    tier: str
    confidence: float
    factors: list[dict] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)


def hazard_evidence(zones: list, lat: float | None, lon: float | None) -> tuple[list[dict], dict]:
    """Ищем опорную точку сейсмичности, в радиус которой попадает объект."""
    if lat is None or lon is None:
        return [], {"status": "no_location"}
    hits = []
    for z in zones:
        d = _dist_m(lat, lon, z.lat, z.lon) / 1000
        if d <= z.radius_km:
            hits.append((d, z))
    if not hits:
        return [], {"status": "no_data", "note": "Для этой точки нет данных о сейсмичности в справочнике"}
    d, z = min(hits, key=lambda h: h[0])
    kind = "seismic_map" if z.source_code != "demo" else "seismic_demo"
    excerpt = f"{z.place}: {z.intensity} баллов ({z.note or z.source_code}), {d:.1f} км от опорной точки"
    return [ev("seismic_intensity", z.intensity, kind, "M5", 1.0, excerpt)], {
        "status": "ok", "intensity": z.intensity, "place": z.place, "source": z.source_code, "distance_km": round(d, 1)}


# ---------------- Макросейсмический метод (Lagomarsino & Giovinazzi, 2006) ----------------
# Индекс уязвимости V (0…1): базовое значение для типа конструкции по EMS-98 плюс поправки ΔV.
# Средняя степень повреждения при интенсивности I (баллы EMS-98/MSK-64):
#     μD = 2,5 · [1 + tanh((I + 6,25·V − 13,1) / 2,3)],  0 — без повреждений … 5 — обрушение.
# Индекс риска на сайте = μD / 5 · 100. Источник: Giovinazzi S., Lagomarsino S. A macroseismic method
# for the vulnerability assessment of buildings, 13 WCEE, 2004; Bull. Earthquake Eng. 4, 2006.
V_BASE = {
    "adobe": 0.90, "masonry_unreinforced": 0.74, "masonry_confined": 0.62, "hybrid_masonry_rc": 0.62,
    "precast_panel": 0.56, "rc_frame": 0.60, "rc_shell": 0.56, "rc_wall": 0.46, "steel_frame": 0.36,
    "timber": 0.45,  # дерево лёгкое и гибкое: при равной балльности повреждается меньше кладки и бетона
}
CODE_SENSITIVE = PRE_CODE_SENSITIVE | {"rc_wall"}
# Эпоха норм сейсмостойкого строительства в СССР и Казахстане: СН-8-57, СНиП II-А.12-69, СНиП II-7-81,
# СНиП РК 2.03-04-2001, СП РК 2.03-30-2017. Поправка меняется плавно (линейно между вехами):
# каждый более поздний год строительства немного снижает уязвимость, а не только переход через веху.
ERA_POINTS = [(1900, 0.14), (1957, 0.10), (1970, 0.06), (1982, 0.02), (2001, -0.02), (2018, -0.06), (2025, -0.08)]
ERA_LABELS = [(1957, "до первых сейсмических норм (СН-8-57)"), (1970, "нормы 1957–1969 гг. — слабые требования"),
              (1982, "нормы СНиП II-А.12-69"), (2001, "нормы СНиП II-7-81"), (2018, "нормы СНиП РК 2.03-04-2001"),
              (9999, "современные нормы СП РК 2.03-30-2017")]
# Насколько тип конструкции зависит от эпохи норм: кладка и бетон — полностью, сталь и дерево — меньше
ERA_WEIGHT = {"steel_frame": 0.8, "timber": 0.5}
# Высота: ΔV = s · ln(этажей / типичная этажность), с ограничением. Каждый этаж сверху повышает уязвимость,
# для кладки — сильнее всего (тяжёлые хрупкие стены), для стали — слабее (лёгкий пластичный каркас).
HEIGHT = {  # система: (s, типичная этажность, мин. ΔV, макс. ΔV, название)
    "masonry": (0.07, 3, -0.06, 0.14, "кладка"),
    "timber": (0.06, 2, -0.04, 0.10, "деревянное здание"),
    "steel_frame": (0.05, 10, -0.12, 0.14, "стальной каркас"),
    "other": (0.04, 5, -0.05, 0.12, "железобетон"),
}
MASONRY = {"adobe", "masonry_unreinforced", "masonry_confined", "hybrid_masonry_rc"}
MU_TIERS = [(1.0, "low"), (2.0, "moderate"), (3.0, "elevated"), (9.0, "high")]


def class_of_v(v: float) -> str:
    """Класс уязвимости EMS-98 по индексу V (границы — середины между центрами классов)."""
    for lim, c in ((0.82, "A"), (0.66, "B"), (0.50, "C"), (0.34, "D"), (0.18, "E")):
        if v >= lim:
            return c
    return "F"


def era_delta(system: str, year: float) -> tuple[float, str]:
    pts = ERA_POINTS
    if year <= pts[0][0]:
        dv = pts[0][1]
    elif year >= pts[-1][0]:
        dv = pts[-1][1]
    else:
        (y0, d0), (y1, d1) = next((pts[i], pts[i + 1]) for i in range(len(pts) - 1) if pts[i][0] <= year <= pts[i + 1][0])
        dv = d0 + (d1 - d0) * (year - y0) / (y1 - y0)
    dv *= ERA_WEIGHT.get(system, 1.0)
    return dv, next(t for lim, t in ERA_LABELS if year < lim)


def floor_delta(system: str, floors: float) -> tuple[float, str]:
    key = "masonry" if system in MASONRY else system if system in HEIGHT else "other"
    s, ref, lo, hi, name = HEIGHT[key]
    f = max(1.0, float(floors))
    dv = min(hi, max(lo, s * math.log(f / ref)))
    where = "ниже" if f < ref else "выше" if f > ref else "как"
    return dv, f"{name} {f:.0f} эт. — {where} типичной этажности ({ref} эт.)"


def macroseismic(system: str, intensity: float | None, year: float | None = None, floors: float | None = None,
                 irregular: bool = False, soft_storey: bool = False, pounding: bool = False) -> dict:
    """V, класс EMS-98, μD, индекс 0–100 и уровень риска. Факторы — с поправкой ΔV (severity = ΔV×100)."""
    v = V_BASE[system]
    factors = []
    def add(code, dv, attr, note):
        if abs(dv) >= 0.0005:
            factors.append({"code": code, "severity": round(dv * 100, 1), "dv": dv, "attribute": attr, "note": note})
    if year:
        dv, txt = era_delta(system, float(year))
        add("pre_code_era" if dv > 0 else "code_era", dv, "year_built", f"{int(year)} г.: {txt}")
    if floors:
        dv, txt = floor_delta(system, float(floors))
        add("tall_masonry" if dv > 0 and system in MASONRY else "height", dv, "floors", txt)
    if irregular:
        add("plan_irregularity", 0.04, "plan_shape", "Нерегулярная форма плана: возможное кручение при колебаниях")
    if soft_storey:
        add("soft_storey", 0.04, "soft_storey", "Гибкий первый этаж: концентрация деформаций в нижнем ярусе")
    if pounding:
        add("pounding", 0.04, None, "Примыкает к соседнему зданию другой высоты: риск соударения корпусов")
    v = min(1.0, max(0.0, v + sum(f.pop("dv") if "dv" in f else f["severity"] / 100 for f in factors)))
    out = {"v": round(v, 3), "vulnerability_class": class_of_v(v), "factors": factors}
    if intensity is None:
        return {**out, "mean_damage": None, "index": None, "tier": "insufficient_data"}
    mu = 2.5 * (1 + math.tanh((float(intensity) + 6.25 * v - 13.1) / 2.3))
    return {**out, "mean_damage": round(mu, 2), "index": round(mu / 5 * 100),
            "tier": next(t for lim, t in MU_TIERS if mu < lim)}


def mixture(probs: dict[str, float], intensity: float, year: float | None = None, floors: float | None = None,
            **flags) -> dict:
    """Материал неизвестен — ожидаемый ущерб по вероятностям ИИ: μD = Σ P(система) · μD(система).
    Так оценка не «прыгает», когда лучшая догадка модели меняется с кладки на сталь."""
    parts = [(p, macroseismic(s, intensity, year, floors, **flags)) for s, p in probs.items() if p > 0 and s in V_BASE]
    tot = sum(p for p, _ in parts) or 1.0
    mu = sum(p * r["mean_damage"] for p, r in parts) / tot
    return {"mean_damage": round(mu, 2), "index": round(mu / 5 * 100), "tier": next(t for lim, t in MU_TIERS if mu < lim),
            "v": round(sum(p * r["v"] for p, r in parts) / tot, 3),
            "weights": {s: round(p / tot, 3) for s, (p, _) in zip([s for s, p in probs.items() if p > 0 and s in V_BASE], parts)}}


WHAT_IF_YEARS = [1930, 1960, 1975, 1990, 2005, 2024]
WHAT_IF_FLOORS = [1, 2, 3, 5, 9, 16, 25, 40]


def what_if(system: str, intensity: float, year: float | None, floors: float | None, mix: dict | None = None, **flags) -> dict:
    """Как изменился бы индекс, будь здание другого года постройки, другой этажности или из другого материала.
    mix — вероятности систем, если материал неизвестен (тогда год и этажность считаются по смеси)."""
    def idx(**kw):
        a = {"intensity": intensity, "year": year, "floors": floors, **flags, **kw}
        if "system" not in kw and mix:
            return mixture(mix, **a)["index"]
        return macroseismic(**{"system": system, **a})["index"]
    return {
        "years": [{"year": y, "index": idx(year=y)} for y in WHAT_IF_YEARS],
        "floors": [{"floors": f, "index": idx(floors=f)} for f in WHAT_IF_FLOORS],
        "systems": sorted(({"system": s_, "index": idx(system=s_)} for s_ in
                           ("adobe", "masonry_unreinforced", "precast_panel", "rc_frame", "rc_wall", "steel_frame", "timber")),
                          key=lambda r: -r["index"]),
    }


def assess(claims: dict[str, FusedClaim], hazard: dict, min_vuln_conf: float = MIN_VULN_CONF,
           pounding: bool = False) -> Screening:
    missing: list[str] = []
    intensity_claim = claims.get("seismic_intensity")
    no_hazard = hazard.get("status") != "ok" or not intensity_claim
    if no_hazard:
        missing.append("Сейсмичность площадки: точка не покрыта справочником сейсмичности")
    ss = claims.get("structural_system")
    if not ss or ss.confidence < min_vuln_conf or ss.value not in EMS98_BASE:
        missing.append(f"{ATTRIBUTES['structural_system'][0]}: достоверность ниже {min_vuln_conf} "
                       "— загрузите ещё ракурсы или укажите вручную")
        return Screening(hazard=hazard, vulnerability_class=None, tier="insufficient_data",
                         confidence=0.0, missing=missing)

    def val(attr, min_conf=0.4):
        c = claims.get(attr)
        if c and c.confidence >= min_conf:
            try:
                return float(c.value)
            except (TypeError, ValueError):
                return c.value
        return None
    year, floors = val("year_built"), val("floors")
    if floors is None and isinstance(val("height_m"), float):
        floors = max(1.0, round(val("height_m") / 3.2))
    if year is None:
        missing.append("Год постройки неизвестен: поправка на эпоху норм не учтена")
    if floors is None:
        missing.append("Этажность неизвестна: поправка на высоту не учтена")
    plan = claims.get("plan_shape")
    soft = claims.get("soft_storey")
    m = macroseismic(ss.value, None if no_hazard else float(intensity_claim.value),
                     year if isinstance(year, float) else None, floors if isinstance(floors, float) else None,
                     irregular=bool(plan and plan.value in ("L", "T", "U", "irregular") and plan.confidence >= 0.4),
                     soft_storey=bool(soft and soft.value == "yes" and soft.confidence >= 0.4), pounding=pounding)
    factors = m["factors"]
    if no_hazard:
        # класс уязвимости и факторы известны, но без опасности площадки уровень риска не выводится
        return Screening(hazard={**hazard, "v": m["v"]}, vulnerability_class=m["vulnerability_class"],
                         tier="insufficient_data", confidence=round(ss.confidence, 3), factors=factors, missing=missing)
    used = [intensity_claim.confidence, ss.confidence] + [claims[f["attribute"]].confidence for f in factors
                                                           if f["attribute"] in claims]
    conf = round(math.prod(used) ** (1 / len(used)), 3)  # геометрическое среднее входов
    return Screening(hazard={**hazard, "v": m["v"], "mean_damage": m["mean_damage"], "index": m["index"]},
                     vulnerability_class=m["vulnerability_class"], tier=m["tier"], confidence=conf,
                     factors=factors, missing=missing)
