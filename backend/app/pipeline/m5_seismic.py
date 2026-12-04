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


def assess(claims: dict[str, FusedClaim], hazard: dict, min_vuln_conf: float = MIN_VULN_CONF) -> Screening:
    missing: list[str] = []
    factors: list[dict] = []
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

    vclass = EMS98_BASE[ss.value]
    year = claims.get("year_built")
    if (year and year.confidence >= 0.4 and float(year.value) < 1957 and ss.value in PRE_CODE_SENSITIVE):
        # до первых союзных норм сейсмостойкого строительства (СН-8-57) — на класс уязвимее;
        # для дерева и стали правило не применяем: их поведение определяется не эпохой норм, а гибкостью
        vclass = CLASSES[max(0, CLASSES.index(vclass) - 1)]
        factors.append({"code": "pre_code_era", "severity": 1, "attribute": "year_built",
                        "note": f"Постройка до 1957 г. ({year.value}): до появления сейсмических норм"})

    plan = claims.get("plan_shape")
    if plan and plan.value in ("L", "T", "U", "irregular") and plan.confidence >= 0.4:
        factors.append({"code": "plan_irregularity", "severity": 1, "attribute": "plan_shape",
                        "note": "Нерегулярная форма плана: возможное кручение при колебаниях"})
    soft = claims.get("soft_storey")
    if soft and soft.value == "yes" and soft.confidence >= 0.4:
        factors.append({"code": "soft_storey", "severity": 1, "attribute": "soft_storey",
                        "note": "Гибкий первый этаж: концентрация деформаций в нижнем ярусе"})
    floors = claims.get("floors")
    if floors and ss.value in ("masonry_unreinforced", "adobe") and float(floors.value) > 4:
        factors.append({"code": "tall_masonry", "severity": 1, "attribute": "floors",
                        "note": f"Кладка высотой {floors.value} эт. — выше типичного диапазона для зоны"})

    if no_hazard:
        # класс уязвимости и факторы известны, но без опасности площадки класс риска не выводится
        conf = round(ss.confidence, 3)
        return Screening(hazard=hazard, vulnerability_class=vclass, tier="insufficient_data",
                         confidence=conf, factors=factors, missing=missing)
    h = int(intensity_claim.value)
    score = (h - 5) + VULN_INDEX[vclass] + sum(f["severity"] for f in factors)
    tier = "low" if score <= 2 else "moderate" if score <= 4 else "elevated" if score <= 6 else "high"
    used = [intensity_claim.confidence, ss.confidence] + [claims[f["attribute"]].confidence for f in factors if f["attribute"] in claims]
    conf = round(math.prod(used) ** (1 / len(used)), 3)  # геометрическое среднее входов
    return Screening(hazard={**hazard, "score": score}, vulnerability_class=vclass, tier=tier,
                     confidence=conf, factors=factors)
