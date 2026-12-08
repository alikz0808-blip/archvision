"""Слияние свидетельств в утверждения (раздел 3.3 docs/architecture.md).

w_i = r_source · p_module
Категориальные атрибуты: score(v) = Σ logit(clip(w_i)) по свидетельствам за v.
  conf(v) = exp(score_v) / (1 + Σ exp(score_u)) — «+1» это нулевая альтернатива
  («ни одно из названных значений»), поэтому одно свидетельство даёт conf = w, а не 1.0.
Числовые: взвешенная медиана, conf = mean(w) · (1 − min(1, IQR / допуск)).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .vocab import ATTRIBUTES, NUMERIC_TOLERANCE

FACT_SOURCE_MIN_R = 0.8
CONFLICT_MIN_W = 0.5
CONFLICT_SCORE_GAP = 1.0
HYPOTHESIS_MAX_CONF = 0.6
DIRECT_MIN_P = 0.75          # значение получено напрямую, а не выведено (вывод по материалам и т. п. — ниже)
CORROBORATED_MIN_CONF = 0.75
WEAK_SOURCES = {"vision", "reconstruction"}


@dataclass
class EvidenceIn:
    attribute: str
    value: object
    source_kind: str
    module: str
    module_confidence: float
    excerpt: str = ""
    snapshot_id: int | None = None


@dataclass
class FusedClaim:
    attribute: str
    value: object
    confidence: float
    status: str
    explanation: str
    alternatives: list = field(default_factory=list)
    evidence: list[tuple[EvidenceIn, float]] = field(default_factory=list)  # (свидетельство, w)


def _clip(p: float) -> float:
    return min(0.97, max(0.03, p))


def logit(p: float) -> float:
    p = _clip(p)
    return math.log(p / (1 - p))


def _key(v: object) -> str:
    return str(v).strip().lower()


def weighted_median(values: list[float], weights: list[float]) -> float:
    pairs = sorted(zip(values, weights))
    total = sum(w for _, w in pairs)
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= total / 2:
            return v
    return pairs[-1][0]


def _iqr(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    s = sorted(values)
    q = lambda f: s[min(len(s) - 1, max(0, round(f * (len(s) - 1))))]  # noqa: E731
    return q(0.75) - q(0.25) if len(s) > 2 else s[-1] - s[0]


def fuse_attribute(attribute: str, items: list[EvidenceIn], reliability: dict[str, float]) -> FusedClaim | None:
    items = [e for e in items if e.value not in (None, "", "unknown") and e.module_confidence > 0]
    if not items:
        return None
    weighted = [(e, reliability.get(e.source_kind, 0.5) * e.module_confidence) for e in items]
    kind = ATTRIBUTES.get(attribute, ("", "text", None, 0))[1]

    # Решение инженера перекрывает остальное (статус verified), но свидетельства остаются видимыми.
    verified = [(e, w) for e, w in weighted if e.source_kind == "engineer_verified"]

    if kind == "number":
        vals = [float(e.value) for e, _ in weighted]
        ws = [w for _, w in weighted]
        value = weighted_median(vals, ws)
        tol = NUMERIC_TOLERANCE.get(attribute, max(1.0, abs(value) * 0.05))
        spread = _iqr(vals)
        conf = (sum(ws) / len(ws)) * (1 - min(1.0, spread / tol))
        # согласованные независимые источники усиливают друг друга
        agree = [w for (e, w) in weighted if abs(float(e.value) - value) <= tol / 2]
        if len(agree) > 1:
            conf = max(conf, 1 - math.prod(1 - w for w in agree))
        strong = [(e, w) for e, w in weighted if w >= CONFLICT_MIN_W]
        strong_vals = [float(e.value) for e, _ in strong]
        conflict = bool(strong_vals) and (max(strong_vals) - min(strong_vals)) > tol
        alternatives = sorted({float(e.value) for e, _ in weighted if float(e.value) != value})
        if value == int(value):
            value = int(value)
            alternatives = [int(a) if a == int(a) else a for a in alternatives]
        alternatives = [{"value": a} for a in alternatives]
    else:
        scores: dict[str, float] = {}
        display: dict[str, object] = {}
        strong_by_val: dict[str, float] = {}
        # Сильнейший источник значения задаёт базу logit(w); каждый следующий согласный только добавляет:
        # у слабого источника (w < 0,5) логит отрицательный, и раньше согласие с ним понижало достоверность.
        for e, w in sorted(weighted, key=lambda ew: -ew[1]):
            k = _key(e.value)
            scores[k] = scores[k] + max(0.0, logit(w)) if k in scores else logit(w)
            display.setdefault(k, e.value)
            if w >= CONFLICT_MIN_W:
                strong_by_val[k] = max(strong_by_val.get(k, 0), w)
        denom = 1 + sum(math.exp(s) for s in scores.values())
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        top_k, top_s = ranked[0]
        value = display[top_k]
        conf = math.exp(top_s) / denom
        conflict = (len(strong_by_val) > 1 and len(ranked) > 1 and (ranked[0][1] - ranked[1][1]) < CONFLICT_SCORE_GAP)
        alternatives = [{"value": display[k], "confidence": round(math.exp(s) / denom, 3)} for k, s in ranked[1:]]

    supporting = [(e, w) for e, w in weighted if _key(e.value) == _key(value)
                  or (kind == "number" and abs(float(e.value) - float(value)) <= NUMERIC_TOLERANCE.get(attribute, 1) / 2)]

    if verified and any(_key(e.value) == _key(value) for e, _ in verified):
        status, conf = "verified", max(conf, 0.95)
        why = "Значение подтверждено пользователем с инженерной ролью."
    elif conflict:
        status = "conflict"
        why = f"Источники с весом ≥ {CONFLICT_MIN_W} дают несовместимые значения, разрыв score < {CONFLICT_SCORE_GAP}."
    elif any(reliability.get(e.source_kind, 0) >= FACT_SOURCE_MIN_R and e.module_confidence >= DIRECT_MIN_P
             for e, _ in supporting) and conf >= HYPOTHESIS_MAX_CONF:
        status = "fact"
        why = f"Есть прямое значение из источника с надёжностью ≥ {FACT_SOURCE_MIN_R}, конфликта нет."
    elif len({e.source_kind for e, _ in supporting}) >= 2 and conf >= CORROBORATED_MIN_CONF:
        status = "fact"
        why = f"Независимые источники ({len({e.source_kind for e, _ in supporting})}) сходятся, достоверность ≥ {CORROBORATED_MIN_CONF}."
    else:
        status = "hypothesis"
        if all(e.source_kind in WEAK_SOURCES for e, _ in supporting):
            why = "Единственная опора — распознавание по фото или реконструкция."
        else:
            why = (f"Нет прямого значения из источника с надёжностью ≥ {FACT_SOURCE_MIN_R}, "
                   f"а сходящиеся источники дают достоверность ниже {CORROBORATED_MIN_CONF}.")

    return FusedClaim(attribute=attribute, value=value, confidence=round(conf, 3), status=status,
                      explanation=why, alternatives=alternatives, evidence=weighted)


def fuse_all(items: list[EvidenceIn], reliability: dict[str, float]) -> dict[str, FusedClaim]:
    by_attr: dict[str, list[EvidenceIn]] = {}
    for e in items:
        by_attr.setdefault(e.attribute, []).append(e)
    out = {}
    for attr, group in by_attr.items():
        fc = fuse_attribute(attr, group, reliability)
        if fc:
            out[attr] = fc
    return out


def overall_confidence(claims: dict[str, FusedClaim]) -> float:
    """Взвешенное среднее по ключевым атрибутам; отсутствующий атрибут считается как 0."""
    total = 0.0
    weight_sum = 0.0
    for attr, (_, _, _, w) in ATTRIBUTES.items():
        if w <= 0:
            continue
        weight_sum += w
        c = claims.get(attr)
        if c and c.status != "conflict":
            total += w * c.confidence
        elif c:
            total += w * c.confidence * 0.5
    return round(total / weight_sum, 3) if weight_sum else 0.0


def weakest_attribute(claims: dict[str, FusedClaim]) -> str | None:
    """Атрибут с наибольшим вкладом в неопределённость — его система предлагает уточнить."""
    gaps = []
    for attr, (_, _, _, w) in ATTRIBUTES.items():
        if w > 0:
            c = claims.get(attr)
            gaps.append((w * (1 - (c.confidence if c else 0)), attr))
    return max(gaps)[1] if gaps else None
