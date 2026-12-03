"""Хранение загруженных фото в базе данных (с откатом на диск для старых записей)."""
from __future__ import annotations

import io

from PIL import Image

from .config import settings
from .models import Media

MAX_SIDE = 2560          # длинная сторона хранимого снимка, px
REENCODE_OVER = 2_500_000  # снимки тяжелее ~2,5 МБ пережимаются


def prepare_upload(data: bytes, content_type: str) -> tuple[bytes, str]:
    """Уменьшает крупный снимок перед записью в БД, сохраняя EXIF (там GPS для M0).

    Бесплатные облачные базы маленькие (Neon — 0,5 ГБ), поэтому 12-мегапиксельный JPEG
    на 6 МБ превращается в ~0,8 МБ без заметной для анализа потери качества.
    """
    with Image.open(io.BytesIO(data)) as img:
        too_big = max(img.size) > MAX_SIDE or len(data) > REENCODE_OVER
        if not too_big:
            return data, content_type
        # Пиксели не поворачиваем, поэтому исходный EXIF (ориентация, GPS, дата) остаётся верным как есть
        exif = img.getexif()
        exif.get_ifd(0x8825)  # подгружаем GPS-блок, чтобы он точно попал в сохранённый файл
        exif.get_ifd(0x8769)  # и блок Exif (дата съёмки)
        out = img.convert("RGB")
        out.thumbnail((MAX_SIDE, MAX_SIDE))
        buf = io.BytesIO()
        out.save(buf, "JPEG", quality=86, optimize=True, exif=exif)
        return buf.getvalue(), "image/jpeg"


def media_bytes(m: Media) -> bytes:
    if m.data is not None:
        return m.data
    path = settings.storage_dir / m.storage_key  # записи, созданные до хранения в БД
    if path.exists():
        return path.read_bytes()
    raise FileNotFoundError(f"Нет данных файла для media #{m.id}")
