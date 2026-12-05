"""Фото Wikimedia Commons через свой сервер.

Wikimedia отвечает 429 (слишком много запросов), когда сайт массово берёт картинки с upload.wikimedia.org,
и фото пропадают. Поэтому каждая картинка скачивается один раз — с User-Agent проекта и паузами при отказе —
сохраняется в базе (таблица photo_cache) и дальше отдаётся с нашего сервера с долгим кешированием в браузере.
Принимаются только адреса upload.wikimedia.org, чтобы прокси нельзя было направить на другие сайты.
"""
from __future__ import annotations

import io
import re
import threading
import time
from urllib.parse import unquote

import httpx
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from .catalog_models import PhotoCache
from .config import settings

WIDTHS = (330, 500, 960, 1280, 1920)  # стандартные ширины превью Wikimedia; 0 — оригинал
BASE = "https://upload.wikimedia.org/wikipedia/commons"
_RE_THUMB = re.compile(r"^https://upload\.wikimedia\.org/wikipedia/commons/thumb/([0-9a-f])/([0-9a-f]{2})/([^/]+)/[^/]+$")
_RE_ORIG = re.compile(r"^https://upload\.wikimedia\.org/wikipedia/commons/([0-9a-f])/([0-9a-f]{2})/([^/?#]+)$")
_lock = threading.Lock()  # к Wikimedia — по одному запросу за раз (вежливо и меньше отказов)


class PhotoError(Exception):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status = status


def parse(url: str) -> tuple[str, str, str] | None:
    """(a, ab, имя файла) для адреса оригинала или превью Commons; иначе None."""
    url = url.split("?")[0]
    m = _RE_THUMB.match(url) or _RE_ORIG.match(url)
    return (m.group(1), m.group(2), m.group(3)) if m else None


def candidates(a: str, ab: str, name: str, width: int) -> list[str]:
    orig = f"{BASE}/{a}/{ab}/{name}"
    if width == 0 or name.lower().endswith((".gif",)):
        return [orig]
    thumb_name = name + (".png" if name.lower().endswith(".svg") else "")
    # превью шире оригинала Wikimedia не отдаёт — тогда берём оригинал
    return [f"{BASE}/thumb/{a}/{ab}/{name}/{width}px-{thumb_name}", orig]


def _download(urls: list[str], tries: int = 4) -> tuple[bytes, str]:
    headers = {"User-Agent": settings.http_user_agent}
    last = "нет ответа"
    with _lock, httpx.Client(timeout=40, follow_redirects=True, headers=headers) as c:
        for url in urls:
            for k in range(tries):
                try:
                    r = c.get(url)
                except httpx.HTTPError as e:
                    last = f"сеть: {e.__class__.__name__}"
                    time.sleep(1 + k)
                    continue
                if r.status_code == 200 and len(r.content) > MAX_DOWNLOAD:
                    raise PhotoError(502, "Файл на Wikimedia слишком большой")
                if r.status_code == 200 and r.content:
                    return r.content, r.headers.get("content-type", "image/jpeg").split(";")[0]
                last = f"HTTP {r.status_code}"
                if r.status_code == 429 or r.status_code >= 500:
                    if k == tries - 1:  # повторов не осталось — сразу сообщаем, без ожидания
                        raise PhotoError(429 if r.status_code == 429 else 502, f"Wikimedia: {last}")
                    time.sleep(min(30, float(r.headers.get("retry-after") or 2 * (k + 1))))
                    continue
                break  # 400/404 — пробуем следующий вариант (оригинал)
    raise PhotoError(429 if "429" in last else 502, f"Wikimedia: {last}")


MAX_DOWNLOAD = 150 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 400_000_000  # снимки Commons бывают по 100+ Мп; декодируем уменьшенными (draft)


def shrink(data: bytes, ctype: str, width: int) -> tuple[bytes, str]:
    """Уменьшить до нужной ширины и пережать: если Wikimedia не дала превью, в базу не должен попасть оригинал."""
    if width == 0 or ctype in ("image/svg+xml", "image/gif"):
        return data, ctype
    try:
        im = Image.open(io.BytesIO(data))
        if im.format == "JPEG":
            im.draft("RGB", (width, width * 4))  # быстрое декодирование сразу в уменьшенном виде
        if im.width <= width and len(data) <= 600_000:
            return data, ctype
        im.thumbnail((width, width * 4), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        if im.mode in ("RGBA", "LA", "P") and ctype == "image/png":
            im.save(out, "PNG", optimize=True)
            return out.getvalue(), "image/png"
        im.convert("RGB").save(out, "JPEG", quality=82, optimize=True, progressive=True)
        return out.getvalue(), "image/jpeg"
    except (OSError, ValueError, Image.DecompressionBombError):
        return data, ctype


def get(db: Session, url: str, width: int, fetch: bool = True, tries: int = 4) -> tuple[bytes, str] | None:
    p = parse(url)
    if not p:
        raise PhotoError(400, "Поддерживаются только фото Wikimedia Commons")
    if width not in WIDTHS and width != 0:
        raise PhotoError(400, f"Ширина должна быть одной из {WIDTHS} или 0")
    key = f"{width}/{unquote(p[2])}"[:400]
    row = db.get(PhotoCache, key)
    if row:
        return row.data, row.content_type
    if not fetch or settings.offline:
        return None
    data, ctype = _download(candidates(*p, width), tries)
    if not ctype.startswith("image/"):
        raise PhotoError(502, "Wikimedia вернула не изображение")
    data, ctype = shrink(data, ctype, width)
    if not db.get(PhotoCache, key):
        db.add(PhotoCache(key=key, content_type=ctype, data=data, size=len(data)))
        db.commit()
    return data, ctype


def direct_url(url: str, width: int) -> str:
    """Прямой адрес на Wikimedia — запасной вариант, пока копии на сервере ещё нет."""
    p = parse(url)
    return candidates(*p, width)[0] if p else url


def stats(db: Session) -> dict:
    rows = db.execute(select(PhotoCache.key, PhotoCache.size)).all()
    return {"files": len(rows), "bytes": sum(r.size for r in rows)}
