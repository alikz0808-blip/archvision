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
