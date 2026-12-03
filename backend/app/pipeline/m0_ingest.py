"""M0 Ingest: EXIF (GPS, дата, направление съёмки), размер и качество снимка."""
from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageOps

from .base import ModuleOutput, ev

GPS_IFD = 0x8825
ImageSource = bytes | Path


def _open(src: ImageSource) -> Image.Image:
    return Image.open(io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else src)
EXIF_IFD = 0x8769


def _to_deg(dms, ref) -> float | None:
    try:
        d, m, s = (float(x) for x in dms)
    except (TypeError, ValueError):
        return None
    val = d + m / 60 + s / 3600
    return -val if str(ref).upper() in ("S", "W") else val


def read_exif(src: ImageSource) -> dict:
    out: dict = {}
    with _open(src) as img:
        out["width"], out["height"] = img.size
        exif = img.getexif()
        gps = exif.get_ifd(GPS_IFD) if exif else {}
        if gps and 2 in gps and 4 in gps:
            lat = _to_deg(gps.get(2), gps.get(1, "N"))
            lon = _to_deg(gps.get(4), gps.get(3, "E"))
            if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
                out["gps"] = {"lat": round(lat, 6), "lon": round(lon, 6)}
            if 17 in gps:
                try:
                    out["direction_deg"] = round(float(gps[17]), 1)
                except (TypeError, ValueError):
                    pass
        sub = exif.get_ifd(EXIF_IFD) if exif else {}
        if sub and 36867 in sub:
            out["taken_at"] = str(sub[36867])
    return out


def normalized_jpeg(src: ImageSource, max_side: int = 1568) -> bytes:
    """Копия для Vision: учтена ориентация EXIF, длинная сторона ≤ 1568 px, JPEG."""
    with _open(src) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=88)
        return buf.getvalue()


def run(src: ImageSource, manual_location: dict | None) -> ModuleOutput:
    data = read_exif(src)
    evidence = []
    quality = "ok"
    if min(data.get("width", 0), data.get("height", 0)) < 600:
        quality = "low_resolution"
    data["quality"] = quality
    if "gps" in data:
        g = data["gps"]
        evidence.append(ev("location", f"{g['lat']:.5f}, {g['lon']:.5f}", "exif", "M0", 1.0, "EXIF GPS снимка"))
    if manual_location:
        evidence.append(ev("location", f"{manual_location['lat']:.5f}, {manual_location['lon']:.5f}",
                           "user_location", "M0", 1.0, "Точка указана пользователем"))
    note = None if evidence else "Нет GPS в EXIF и точка не указана — геопривязка, контекст и сейсмика будут неполными."
    return ModuleOutput(status="done", data=data, evidence=evidence, note=note)
