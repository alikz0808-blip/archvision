"""«Спросить ИИ» о конкретном здании.

Контекст собирается только из разбора объекта (Wikidata, Википедия, OSM, своя модель, скрининг) — ИИ отвечает
по этим данным и говорит, когда сведений нет. Два режима:
  • claude — если задан ANTHROPIC_API_KEY: Claude отвечает свободно, но опирается на карточку здания;
  • local  — без ключа: ответ собирается из тех же данных по ключевым словам вопроса (работает всегда).
"""
from __future__ import annotations

import os
import re

import anthropic

from .config import settings
from .serialize import value_label

MAX_Q = 600
MAX_TURNS = 8

SYSTEM = (
    "Ты — ассистент сайта ArchVision AI (команда GASA Vision). Отвечаешь на вопросы об одном конкретном здании. "
    "Главный источник — карточка здания ниже: сведения из Wikidata, Википедии, OpenStreetMap, прогноз своей модели "
    "сайта и предварительный сейсмический скрининг. Опирайся на карточку и называй источник («по Wikidata», «по OSM», "
    "«модель сайта считает…»). Общеизвестные факты об архитектуре и истории можно добавлять, но помечай их как общие "
    "сведения, а не данные карточки. Если ответа нет ни в карточке, ни в надёжных общих знаниях — так и скажи. "
    "Сейсмический результат — только скрининг, не заключение о безопасности; не выдавай его за экспертизу. "
    "Если вопрос не связан со зданием, архитектурой, строительством или сейсмикой (рецепты, кино, политика, задачи "
    "и т. п.), вежливо откажи в одном-двух предложениях и предложи спросить о здании; на приветствие и благодарность "
    "ответь коротко и дружелюбно. "
    "Отвечай по-русски, коротко и по делу: 2–6 предложений или короткий список. Без markdown-заголовков."
)


# ---------------- карточка здания ----------------
def _claim(a: dict, attr: str) -> dict | None:
    return next((c for c in a["claims"] if c["attribute"] == attr), None)


def card(a: dict) -> str:
    """Текстовая карточка здания из разбора — общая для обоих режимов."""
    L = [f"Здание: {a['name_full_ru']}" + (f" ({a['name_en']})" if a.get("name_en") else ""),
         f"Место: {', '.join(x for x in (a.get('city'), a.get('country')) if x)}; координаты {a['coords']['lat']:.5f}, {a['coords']['lon']:.5f}"]
    if a.get("architects"):
        L.append("Архитектор(ы): " + ", ".join(x["name"] for x in a["architects"]))
    if a.get("styles"):
        L.append("Стиль: " + ", ".join(x["name"] for x in a["styles"]))
    if a.get("year"):
        L.append(f"Год: {a['year']}")
    if a.get("height_m"):
        L.append(f"Высота: {a['height_m']:g} м")
    if a.get("floors"):
        L.append(f"Этажей: {a['floors']}")
    if a.get("materials"):
        L.append("Материалы: " + ", ".join(a["materials"]))
    if a.get("structural_system"):
        L.append("Несущая система: " + value_label("structural_system", a["structural_system"]))
    if a.get("structural_note"):
        L.append("О конструкции: " + a["structural_note"])
    if a.get("building_type"):
        L.append("Тип здания: " + value_label("building_type", a["building_type"]))
    if a.get("heritage"):
        L.append("Охранный статус: " + ", ".join(a["heritage"]))
    if a.get("extract_ru"):
        L.append("Из Википедии: " + a["extract_ru"])
    for n in a.get("notes") or []:
        L.append("Заметка: " + n)
    fp = a.get("footprint")
    if fp:
        L.append(f"Контур по OSM: площадь ≈ {fp['area_m2']} м², габариты ≈ {fp['length_m']} × {fp['width_m']} м, "
                 f"форма плана: {value_label('plan_shape', fp['shape']) if fp.get('shape') else 'не определена'}")
    r = a["risk"]
    if r["tier"] == "insufficient_data":
        L.append("Сейсмический скрининг: недостаточно данных — " + "; ".join(r.get("missing") or []))
    else:
        L.append(f"Сейсмический скрининг (предварительный): {r['tier_label']}, класс уязвимости EMS-98 {r['vulnerability_class']}, "
                 f"сейсмичность площадки {r['hazard'].get('intensity', '—')} баллов, достоверность {round(r['confidence'] * 100)}%")
        for f in r.get("factors") or []:
            L.append(f"  фактор: {f.get('note') or f.get('code')}")
    ml = a.get("ml")
    if ml:
        L.append(f"Своя модель сайта (версия {ml.get('version')}): группа конструкции «{ml['label']}», вероятность {round(ml['probability'] * 100)}%")
    sims = a.get("similar") or []
    if sims:
        L.append("Похожие здания (по модели): " + ", ".join(s["name_ru"] for s in sims[:5]))
    weak = a.get("weakest_attribute")
    if weak:
        L.append(f"Наименее надёжное поле: {weak}")
    L.append(f"Общая достоверность разбора: {round(a['overall_confidence'] * 100)}%")
    return "\n".join(L)


# ---------------- локальный режим ----------------
TOPICS: list[tuple[str, tuple[str, ...]]] = [
    ("architect", ("архитект", "автор", "кто построил", "кто спроектир", "проектиров", "построил")),
    ("year", ("год", "когда", "построен", "постро", "век", "дата", "сколько лет", "возраст")),
    ("style", ("стил", "направлен", "эпох")),
    ("material", ("материал", "из чего", "кирпич", "камен", "бетон", "стал", "дерев")),
    ("structure", ("конструк", "несущ", "каркас", "свод", "фундамент")),
    ("size", ("высот", "этаж", "размер", "площад", "больш", "габарит", "длин", "ширин")),
    ("seismic", ("сейсм", "землетряс", "риск", "безопас", "устойчив", "опасн", "ems", "уязвим")),
    ("ml", ("модел", "ии", "нейро", "предсказ", "ai", "алгоритм", "точност")),
    ("similar", ("похож", "аналог", "сравн", "как у")),
    ("place", ("где", "город", "стран", "наход", "адрес", "координат", "располож")),
    ("plan", ("план", "контур", "генплан", "форма", "osm")),
    ("heritage", ("юнеско", "наслед", "охран", "памятник", "статус")),
    ("history", ("истор", "расскаж", "что это", "описан", "интерес", "факт", "о здании", "кратко")),
]


def _has(q: str, key: str) -> bool:
    """Ключ ищется с начала слова: «год» есть в «года», но не в «сегодня» и «погода»."""
    return re.search(r"(?<![а-яёa-z0-9])" + re.escape(key), q) is not None


GREETING = ("привет", "здравств", "добрый день", "добрый вечер", "доброе утро", "салем", "сәлем", "hello", "hi")
THANKS = ("спасибо", "благодар", "рахмет", "thanks", "thank you")


def _topics(q: str) -> list[str]:
    """Темы вопроса о здании. Пустой список — вопрос не о здании."""
    q = q.lower()
    return [t for t, keys in TOPICS if any(_has(q, k) for k in keys)]


BUILDING_WORDS = ("здани", "сооружен", "постройк", "объект", "памятник", "башн", "собор", "храм", "мечет", "церк", "мост", "дворец", "театр", "музе")


def _about_building(a: dict, q: str) -> bool:
    """Вопрос без ключевых тем, но явно о здании: упомянуто его название или слово «здание»."""
    q = q.lower()
    names = " ".join(x for x in (a.get("name_ru"), a.get("name_en")) if x).lower()
    words = [w for w in re.findall(r"[а-яёa-z]{4,}", names)]
    return any(_has(q, k) for k in BUILDING_WORDS) or any(_has(q, w[:max(4, len(w) - 2)]) for w in words)


def _small_talk(q: str) -> str | None:
    q = q.lower().strip(" !.?,")
    if any(_has(q, k) for k in THANKS):
        return "thanks"
    if any(_has(q, k) for k in GREETING) and len(q.split()) <= 4:
        return "greeting"
    return None


HINT = "архитектор и история, стиль, материалы и конструкция, размеры, сейсмический риск, похожие здания"


def off_topic_answer(a: dict, question: str) -> str:
    """Вежливый ответ на вопрос не о здании: что умеет помощник и что можно спросить."""
    name = a["name_ru"]
    kind = _small_talk(question)
    if kind == "greeting":
        return f"Здравствуйте! Я отвечаю на вопросы о здании «{name}»: {HINT}. Например: «Кто архитектор и когда построено?»"
    if kind == "thanks":
        return f"Пожалуйста! Если появятся ещё вопросы о здании «{name}» — спрашивайте."
    return (f"К сожалению, на этот вопрос я не отвечу: я помогаю только с вопросами о здании «{name}» — {HINT}. "
            "Попробуйте, например: «Из каких материалов и какая конструкция?»")


def local_answer(a: dict, question: str) -> str:
    out = []
    name = a["name_ru"]
    topics = _topics(question) or (["history"] if _about_building(a, question) else [])
    if not topics:
        return off_topic_answer(a, question)
    for t in topics[:3]:
        if t == "architect":
            arch = [x["name"] for x in a.get("architects") or []]
            src = next((c["evidence"][0].get("source_title") for c in a.get("claims") or []
                        if c.get("attribute") == "architect" and c.get("evidence")), None) or "Wikidata"
            src = "редакционной справке GASA Vision" if "едакцион" in src else src
            out.append(f"Архитектор: {', '.join(arch)} (по {src})." if arch else "Архитектор в данных не указан.")
        elif t == "year":
            if a.get("year"):
                c = _claim(a, "year_built")
                conf = f" (достоверность {round(c['confidence'] * 100)}%)" if c else ""
                out.append(f"{name} — {a['year']} год{conf}.")
            else:
                out.append("Год постройки в данных не указан.")
        elif t == "style":
            st = [x["name"] for x in a.get("styles") or []]
            out.append(f"Стиль: {', '.join(st)}." if st else "Стиль в данных не указан.")
        elif t == "material":
            m = a.get("materials") or []
            out.append(f"Материалы: {', '.join(m)}." if m else "Материалы в данных не указаны.")
        elif t == "structure":
            s = a.get("structural_system")
            txt = f"Несущая система: {value_label('structural_system', s)}." if s else "Несущая система достоверно не известна."
            if a.get("structural_note"):
                txt += " " + a["structural_note"] + "."
            out.append(txt)
        elif t == "size":
            parts = []
            if a.get("height_m"):
                parts.append(f"высота {a['height_m']:g} м")
            if a.get("floors"):
                parts.append(f"{a['floors']} этажей")
            fp = a.get("footprint")
            if fp:
                parts.append(f"площадь застройки ≈ {fp['area_m2']} м² ({fp['length_m']} × {fp['width_m']} м по контуру OSM)")
            out.append(("Размеры: " + ", ".join(parts) + ".") if parts else "Размеры в данных не указаны.")
        elif t == "seismic":
            r = a["risk"]
            if r["tier"] == "insufficient_data":
                out.append("Сейсмический скрининг: недостаточно данных. " + "; ".join(r.get("missing") or []) + ".")
            else:
                out.append(f"Предварительный сейсмический скрининг: {r['tier_label'].lower()}, класс уязвимости EMS-98 «{r['vulnerability_class']}», "
                           f"сейсмичность площадки {r['hazard'].get('intensity', '—')} баллов. Это скрининг для расстановки приоритетов, а не экспертиза.")
        elif t == "ml":
            ml = a.get("ml")
            out.append(f"Своя модель сайта относит здание к группе «{ml['label']}» с вероятностью {round(ml['probability'] * 100)}%. "
                       "Подробно о модели — на странице «ИИ-модель»." if ml else "Модель ещё не обучена.")
        elif t == "similar":
            sims = a.get("similar") or []
            out.append("Похожие по признакам здания: " + ", ".join(s["name_ru"] for s in sims[:5]) + "." if sims else "Похожих зданий модель не нашла.")
        elif t == "place":
            out.append(f"{name} находится: {', '.join(x for x in (a.get('city'), a.get('country')) if x)} "
                       f"({a['coords']['lat']:.4f}, {a['coords']['lon']:.4f}).")
        elif t == "plan":
            fp = a.get("footprint")
            out.append(f"По контуру OpenStreetMap: площадь ≈ {fp['area_m2']} м², форма плана — {value_label('plan_shape', fp['shape']).lower()}, "
                       f"{fp['vertices']} вершин в контуре." if fp else "Контура здания в OpenStreetMap нет.")
        elif t == "heritage":
            h = a.get("heritage") or []
            out.append(f"Охранный статус: {', '.join(h)}." if h else "Сведений об охранном статусе нет.")
        elif t == "history":
            txt = a.get("extract_ru") or ""
            notes = " ".join(a.get("notes") or [])
            out.append((txt + (" " + notes if notes else "")).strip() or f"Подробного описания {name} в данных нет.")
    return " ".join(dict.fromkeys(out))


# ---------------- режим Claude ----------------
def claude_available() -> bool:
    return not settings.offline and bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def claude_answer(a: dict, question: str, history: list[dict]) -> str | None:
    msgs = []
    for h in history[-MAX_TURNS:]:
        role = "assistant" if h.get("role") == "assistant" else "user"
        text = str(h.get("text", ""))[:2000]
        if text:
            msgs.append({"role": role, "content": text})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    msgs.append({"role": "user", "content": question})
    try:
        r = anthropic.Anthropic().beta.messages.create(
            model=settings.vision_model,
            max_tokens=2000,
            system=[{"type": "text", "text": SYSTEM}, {"type": "text", "text": "Карточка здания:\n" + card(a)}],
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=msgs,
        )
    except (anthropic.APIStatusError, anthropic.APIConnectionError):
        return None
    if r.stop_reason == "refusal":
        return "На этот вопрос ИИ отвечать не будет. Спросите что-нибудь о здании: архитектура, история, конструкция, риск."
    text = "".join(b.text for b in r.content if b.type == "text").strip()
    return text or None


SUGGESTIONS = ["Кто архитектор и когда построено?", "Из каких материалов и какая конструкция?",
               "Насколько здание устойчиво к землетрясениям?", "Какие здания похожи на это?", "Расскажи кратко историю"]


def answer(a: dict, question: str, history: list[dict] | None = None) -> dict:
    question = re.sub(r"\s+", " ", question).strip()[:MAX_Q]
    if claude_available():
        text = claude_answer(a, question, history or [])
        if text:
            return {"answer": text, "mode": "claude"}
    if not _topics(question) and not _about_building(a, question):
        return {"answer": off_topic_answer(a, question), "mode": "off_topic"}
    return {"answer": local_answer(a, question), "mode": "local"}
