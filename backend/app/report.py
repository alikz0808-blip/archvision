"""PDF «Краткая сводка» (раздел 4.3). fpdf2 + системный TTF-шрифт с кириллицей."""
from __future__ import annotations

import io
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from PIL import Image, ImageOps

from .models import AnalysisRun, Building
from .serialize import run_full
from .storage import media_bytes

FONT_CANDIDATES = [
    (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf")),
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")),
    (Path("/Library/Fonts/Arial Unicode.ttf"), Path("/Library/Fonts/Arial Unicode.ttf")),
]
DISCLAIMER = ("Предварительный аналитический скрининг. Не является заключением инженерного обследования "
              "или экспертизы проекта.")
INK, MUTED, BRONZE = (29, 27, 25), (122, 113, 105), (139, 106, 78)


def _font_paths() -> tuple[Path, Path]:
    for regular, bold in FONT_CANDIDATES:
        if regular.exists():
            return regular, bold if bold.exists() else regular
    raise RuntimeError("Не найден TTF-шрифт с кириллицей для PDF")


class _PDF(FPDF):
    footer_text = ""

    def footer(self):
        self.set_y(-14)
        self.set_font("Body", size=7.5)
        self.set_text_color(*MUTED)
        self.multi_cell(0, 3.6, self.footer_text, align="C")


def summary_pdf(building: Building, run: AnalysisRun, photo: bytes | None) -> bytes:
    data = run_full(run)
    regular, bold = _font_paths()
    pdf = _PDF(format="A4")
    pdf.add_font("Body", "", str(regular))
    pdf.add_font("Body", "B", str(bold))
    pdf.footer_text = f"{DISCLAIMER}  ·  ArchVision AI {run.pipeline_version}  ·  объект #{building.id}, версия v{run.version}, " \
                      f"{run.finished_at:%d.%m.%Y %H:%M} UTC"
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_page()

    pdf.set_font("Body", "B", 8)
    pdf.set_text_color(*BRONZE)
    pdf.cell(0, 5, "ArchVision AI · КРАТКАЯ СВОДКА", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(*INK)
    pdf.set_font("Body", "B", 20)
    pdf.multi_cell(0, 9, building.title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Body", "", 9)
    pdf.set_text_color(*MUTED)
    loc = f"{building.lat:.5f}, {building.lon:.5f} ({building.location_source})" if building.lat is not None else "нет координат"
    pdf.multi_cell(0, 5, f"Координаты: {loc}   ·   Режим: {run.mode}   ·   Достоверность прогона: "
                         f"{(run.overall_confidence or 0):.2f}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(3)

    y0 = pdf.get_y()
    if photo:
        with Image.open(io.BytesIO(photo)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((900, 900))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=82)
        pdf.image(buf, x=pdf.l_margin, y=y0, w=70)
    x_right = pdf.l_margin + 76
    pdf.set_xy(x_right, y0)
    risk = data["risk"]
    if risk:
        pdf.set_font("Body", "B", 8)
        pdf.set_text_color(*MUTED)
        pdf.cell(0, 5, "КЛАСС СЕЙСМИЧЕСКОГО СКРИНИНГА", new_x=XPos.LEFT, new_y=YPos.NEXT)
        pdf.set_font("Body", "B", 18)
        pdf.set_text_color(*INK)
        pdf.cell(0, 9, risk["tier_label"], new_x=XPos.LEFT, new_y=YPos.NEXT)
        pdf.set_font("Body", "", 9)
        hz = risk["hazard"]
        lines = []
        if risk["vulnerability_class"]:
            lines.append(f"Класс уязвимости EMS-98: {risk['vulnerability_class']}")
        if hz.get("intensity"):
            lines.append(f"Сейсмичность площадки: {hz['intensity']} баллов ({hz.get('source')})")
        lines += [f"• {f['note']}" for f in risk["factors"]]
        lines += [f"Не хватает: {m}" for m in risk["missing"]]
        for ln in lines:
            pdf.set_x(x_right)
            pdf.multi_cell(0, 4.8, ln, new_x=XPos.LEFT, new_y=YPos.NEXT)
    pdf.set_y(max(pdf.get_y(), y0 + 72) + 4)

    pdf.set_font("Body", "B", 11)
    pdf.set_text_color(*INK)
    pdf.cell(0, 7, "Утверждения", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    widths = (52, 62, 20, 22, 26)
    pdf.set_font("Body", "B", 8)
    pdf.set_text_color(*MUTED)
    for w, h in zip(widths, ("Атрибут", "Значение", "Достов.", "Статус", "Источники")):
        pdf.cell(w, 6, h)
    pdf.ln(6)
    pdf.set_font("Body", "", 8.5)
    pdf.set_text_color(*INK)
    for c in data["claims"]:
        srcs = ", ".join(sorted({e["source_kind"] for e in c["evidence"]}))
        row = (c["label"], c["value_label"], f"{c['confidence']:.2f}", c["status_label"], srcs)
        heights = [pdf.multi_cell(w, 4.6, t, dry_run=True, output="LINES") for w, t in zip(widths, row)]
        h = 4.6 * max(len(x) for x in heights) + 1.5
        if pdf.get_y() + h > pdf.page_break_trigger:
            pdf.add_page()
        y = pdf.get_y()
        x = pdf.l_margin
        for w, t in zip(widths, row):
            pdf.set_xy(x, y + 0.8)
            pdf.multi_cell(w, 4.6, t)
            x += w
        pdf.set_y(y + h)
        pdf.set_draw_color(220, 214, 205)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())

    conflicts = [c for c in data["claims"] if c["status"] == "conflict"]
    if conflicts:
        pdf.ln(4)
        pdf.set_font("Body", "B", 10)
        pdf.cell(0, 6, "Конфликты источников", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_font("Body", "", 8.5)
        for c in conflicts:
            alts = "; ".join(a["value_label"] for a in c["alternatives"])
            pdf.multi_cell(0, 4.6, f"{c['label']}: {c['value_label']} или {alts}. {c['explanation']}",
                           new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    return bytes(pdf.output())


def photo_bytes_for(building: Building) -> bytes | None:
    photo = next((m for m in reversed(building.media) if m.kind == "photo"), None)
    if not photo:
        return None
    try:
        return media_bytes(photo)
    except FileNotFoundError:
        return None


# ---------------- PDF объекта каталога ----------------
def _fetch_photo(url: str | None) -> bytes | None:
    from .config import settings
    if not url or settings.offline:
        return None
    try:
        import httpx
        r = httpx.get(url, headers={"User-Agent": settings.http_user_agent}, timeout=8, follow_redirects=True)
        r.raise_for_status()
        return r.content
    except Exception:  # noqa: BLE001 — без фото отчёт всё равно нужен
        return None


def catalog_pdf(a: dict) -> bytes:
    regular, bold = _font_paths()
    pdf = _PDF(format="A4")
    pdf.add_font("Body", "", str(regular))
    pdf.add_font("Body", "B", str(bold))
    pdf.footer_text = f"{DISCLAIMER}  ·  ArchVision AI · GASA Vision  ·  каталог: {a['slug']}"
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_page()
    pdf.set_font("Body", "B", 8)
    pdf.set_text_color(*BRONZE)
    pdf.cell(0, 5, f"ArchVision AI · РАЗБОР ОБЪЕКТА · {a['city'] or ''}, {a['country'] or ''}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_text_color(*INK)
    pdf.set_font("Body", "B", 22)
    pdf.multi_cell(0, 10, a["name_ru"], new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Body", "", 9)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(0, 5, f"{a['name_full_ru']} · {a['name_en'] or ''}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(3)
    y0 = pdf.get_y()
    photo = _fetch_photo(a["photos"][0]["url"] if a["photos"] else None)
    if photo:
        try:
            with Image.open(io.BytesIO(photo)) as im:
                im = im.convert("RGB")
                im.thumbnail((900, 900))
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=82)
            pdf.image(buf, x=pdf.l_margin, y=y0, w=80)
            p = a["photos"][0]
            pdf.set_xy(pdf.l_margin, pdf.get_y() + 1)
        except Exception:  # noqa: BLE001
            photo = None
    x_right = pdf.l_margin + (86 if photo else 0)
    pdf.set_xy(x_right, y0)
    rows = [("Архитектор", ", ".join(x["name"] for x in a["architects"]) or "—"), ("Год", str(a["year"] or "—")),
            ("Стиль", ", ".join(x["name"] for x in a["styles"]) or "—"),
            ("Конструкция", next((c["value_label"] for c in a["claims"] if c["attribute"] == "structural_system"), "—")),
            ("Высота", f"{a['height_m']} м" if a["height_m"] else "—"),
            ("Класс EMS-98", a["risk"]["vulnerability_class"] or "—"), ("Скрининг", a["risk"]["tier_label"]),
            ("Достоверность", f"{a['overall_confidence']:.2f}")]
    if a.get("ml"):
        rows.append(("Прогноз ИИ", f"{a['ml']['label']} (p={a['ml']['probability']:.2f})"))
    for k, v in rows:
        pdf.set_x(x_right)
        pdf.set_font("Body", "B", 8)
        pdf.set_text_color(*MUTED)
        pdf.cell(30, 6, k.upper())
        pdf.set_font("Body", "", 9.5)
        pdf.set_text_color(*INK)
        pdf.multi_cell(0, 6, v, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_y(max(pdf.get_y(), y0 + (62 if photo else 0)) + 4)
    if photo:
        p = a["photos"][0]
        pdf.set_font("Body", "", 7)
        pdf.set_text_color(*MUTED)
        pdf.multi_cell(0, 3.6, f"Фото: {p['author'] or 'автор не указан'} · {p['license']} · {p['page']}",
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    if a.get("extract_ru"):
        pdf.ln(2)
        pdf.set_font("Body", "", 9.5)
        pdf.set_text_color(*INK)
        pdf.multi_cell(0, 5, a["extract_ru"], new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(3)
    _claims_table(pdf, a["claims"])
    pdf.ln(3)
    pdf.set_font("Body", "B", 10)
    pdf.cell(0, 6, "Источники", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Body", "", 8)
    srcs = [f"Wikidata: {a['sources']['wikidata']}" if a["sources"].get("wikidata") else None,
            f"Википедия: {a['wiki_ru']}" if a.get("wiki_ru") else None,
            f"Генплан: {a['sources']['osm_license']}" + (f", снимок {a['sources']['osm_retrieved']}" if a['sources'].get('osm_retrieved') else "")]
    for s in filter(None, srcs):
        pdf.multi_cell(0, 4.4, s, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    return bytes(pdf.output())


def _claims_table(pdf, claims: list[dict]) -> None:
    pdf.set_font("Body", "B", 11)
    pdf.set_text_color(*INK)
    pdf.cell(0, 7, "Утверждения", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    widths = (50, 66, 18, 22, 26)
    pdf.set_font("Body", "B", 8)
    pdf.set_text_color(*MUTED)
    for w, h in zip(widths, ("Атрибут", "Значение", "Достов.", "Статус", "Источники")):
        pdf.cell(w, 6, h)
    pdf.ln(6)
    pdf.set_font("Body", "", 8.5)
    pdf.set_text_color(*INK)
    for c in claims:
        srcs = ", ".join(sorted({e["source_kind"] for e in c["evidence"]}))
        row = (c["label"], str(c["value_label"])[:160], f"{c['confidence']:.2f}", c["status_label"], srcs)
        lines = [pdf.multi_cell(w, 4.6, t, dry_run=True, output="LINES") for w, t in zip(widths, row)]
        h = 4.6 * max(len(x) for x in lines) + 1.5
        if pdf.get_y() + h > pdf.page_break_trigger:
            pdf.add_page()
        y, x = pdf.get_y(), pdf.l_margin
        for w, t in zip(widths, row):
            pdf.set_xy(x, y + 0.8)
            pdf.multi_cell(w, 4.6, t)
            x += w
        pdf.set_y(y + h)
        pdf.set_draw_color(220, 214, 205)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())