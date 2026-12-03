"""M1 Классификация по фото через Claude Vision (структурированный ответ).

Модель оценивает только то, что видно на снимке. Данные OSM и Wikidata ей не передаются:
так свидетельства остаются независимыми и не учитываются в слиянии дважды
(обратная связь M2/M3 → M1 запланирована на v1.5).
"""
from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import Literal

import anthropic
from pydantic import BaseModel, Field

from ..config import settings
from .base import ModuleOutput, ev
from .m0_ingest import normalized_jpeg

Structural = Literal["masonry_unreinforced", "masonry_confined", "rc_frame", "rc_wall", "precast_panel",
                     "steel_frame", "timber", "adobe", "unknown"]
Plan = Literal["rectangular", "L", "T", "U", "irregular", "unknown"]
Facade = Literal["brick", "concrete", "glass", "stone", "plaster", "metal", "wood", "unknown"]
BType = Literal["residential_multi", "residential_single", "school", "hospital", "office", "commercial",
                "industrial", "religious", "public", "other"]
YesNo = Literal["yes", "no", "unknown"]


class Judged(BaseModel):
    confidence: float = Field(description="Уверенность от 0 до 1 именно по этому снимку")
    observation: str = Field(description="Что на фото подтверждает вывод, 1 короткое предложение по-русски")


class StructuralJ(Judged):
    value: Structural


class PlanJ(Judged):
    value: Plan


class FacadeJ(Judged):
    value: Facade


class TypeJ(Judged):
    value: BType


class SoftJ(Judged):
    value: YesNo


class FloorsJ(Judged):
    value: int | None = Field(description="Число надземных этажей; null, если не видно")


class EraJ(Judged):
    decade_start: int | None = Field(description="Вероятное начало десятилетия постройки, напр. 1980; null, если не оценить")
    style: str = Field(description="Стиль или эпоха по-русски, напр. «поздний советский модернизм»")


class Classification(BaseModel):
    is_building_photo: bool
    structural_system: StructuralJ
    floors: FloorsJ
    plan_shape: PlanJ
    facade_material: FacadeJ
    building_type: TypeJ
    soft_storey: SoftJ
    era: EraJ


SYSTEM = (
    "Ты — инженер-архитектор, который делает предварительный визуальный осмотр здания по одному фото. "
    "Оценивай только то, что действительно видно на снимке, и не додумывай. "
    "Если признак по фото не определить, ставь value \"unknown\" (или null) и низкую уверенность. "
    "Уверенность калибруй честно: 0.9+ только когда признак однозначно виден "
    "(например, этажи пересчитываются по окнам); несущую систему по фасаду редко можно определить увереннее 0.7. "
    "«Гибкий первый этаж» означает: первый этаж заметно открытее верхних (витрины, пилоны, парковка)."
)


def _model_versions() -> dict:
    return {"M1": settings.vision_model}


def run(image_path: Path) -> ModuleOutput:
    if settings.offline:
        return ModuleOutput(status="skipped", note="Внешние API отключены (ARCHVISION_OFFLINE=1)")
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        return ModuleOutput(status="skipped", note="Нет ANTHROPIC_API_KEY — классификация по фото пропущена. "
                                                   "Признаки можно указать вручную (роль «Архитектор»).")
    image_b64 = base64.standard_b64encode(normalized_jpeg(image_path)).decode()
    client = anthropic.Anthropic()
    try:
        response = client.beta.messages.parse(
            model=settings.vision_model,
            max_tokens=16000,
            system=SYSTEM,
            output_config={"effort": settings.vision_effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image_b64}},
                {"type": "text", "text": "Оцени признаки здания на фото."},
            ]}],
            output_format=Classification,
        )
    except anthropic.AuthenticationError:
        return ModuleOutput(status="failed", note="Claude API: ключ не принят")
    except anthropic.RateLimitError:
        return ModuleOutput(status="failed", note="Claude API: превышен лимит запросов, повторите позже")
    except anthropic.APIStatusError as e:
        return ModuleOutput(status="failed", note=f"Claude API: ошибка {e.status_code}")
    except anthropic.APIConnectionError:
        return ModuleOutput(status="failed", note="Claude API: нет соединения")

    if response.stop_reason == "refusal":
        return ModuleOutput(status="failed", note="Claude отказался обрабатывать снимок")
    c: Classification | None = response.parsed_output
    if c is None:
        return ModuleOutput(status="failed", note=f"Claude вернул неполный ответ (stop_reason={response.stop_reason})")
    if not c.is_building_photo:
        return ModuleOutput(status="done", data={"is_building_photo": False}, note="На фото не распознано здание")

    clip = lambda p: max(0.0, min(1.0, p))  # noqa: E731
    out = []
    for attr, j in (("structural_system", c.structural_system), ("plan_shape", c.plan_shape),
                    ("facade_material", c.facade_material), ("building_type", c.building_type),
                    ("soft_storey", c.soft_storey)):
        if j.value != "unknown":
            out.append(ev(attr, j.value, "vision", "M1", clip(j.confidence), j.observation))
    if c.floors.value:
        out.append(ev("floors", c.floors.value, "vision", "M1", clip(c.floors.confidence), c.floors.observation))
    if c.era.decade_start:
        # десятилетие — грубая оценка года: середина десятилетия
        out.append(ev("year_built", c.era.decade_start + 5, "vision", "M1", clip(c.era.confidence) * 0.6, c.era.observation))
    if c.era.style:
        out.append(ev("style", c.era.style, "vision", "M1", clip(c.era.confidence), c.era.observation))
    return ModuleOutput(status="done", data={"model": response.model, "raw": c.model_dump()}, evidence=out)
