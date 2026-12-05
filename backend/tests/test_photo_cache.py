"""Фото Wikimedia через свой сервер: разбор адресов, защита от чужих адресов, отдача из кеша."""
from app import photo_cache
from app.catalog_models import PhotoCache
from app.db import SessionLocal

THUMB = "https://upload.wikimedia.org/wikipedia/commons/thumb/0/08/Laeken_Atomium_06.jpg/1920px-Laeken_Atomium_06.jpg"
ORIG = "https://upload.wikimedia.org/wikipedia/commons/0/08/Laeken_Atomium_06.jpg"


def test_parse_and_candidates():
    assert photo_cache.parse(THUMB) == ("0", "08", "Laeken_Atomium_06.jpg")
    assert photo_cache.parse(ORIG + "?utm=1") == ("0", "08", "Laeken_Atomium_06.jpg")
    assert photo_cache.parse("https://evil.example/x.jpg") is None
    c = photo_cache.candidates("0", "08", "Laeken_Atomium_06.jpg", 500)
    assert c == [THUMB.replace("1920px", "500px"), ORIG]
    assert photo_cache.candidates("a", "ab", "Plan.svg", 1280)[0].endswith("/1280px-Plan.svg.png")


def test_endpoint_rejects_foreign_and_bad_width(client):
    assert client.get("/api/img/wm", params={"u": "https://evil.example/x.jpg"}).status_code == 400
    assert client.get("/api/img/wm", params={"u": THUMB, "w": 777}).status_code == 400


def test_endpoint_serves_cached_copy_and_redirects_when_missing(client):
    with SessionLocal() as db:
        db.merge(PhotoCache(key="500/Laeken_Atomium_06.jpg", content_type="image/jpeg", data=b"\xff\xd8jpeg", size=6))
        db.commit()
    r = client.get("/api/img/wm", params={"u": THUMB, "w": 500})
    assert r.status_code == 200 and r.content == b"\xff\xd8jpeg" and "max-age" in r.headers["cache-control"]
    r = client.get("/api/img/wm", params={"u": THUMB, "w": 960}, follow_redirects=False)  # офлайн и копии нет
    assert r.status_code == 302 and r.headers["location"] == THUMB.replace("1920px", "960px")


def test_shrink_never_keeps_huge_original():
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (3000, 2000), (120, 90, 60)).save(buf, "JPEG", quality=95)
    data, ctype = photo_cache.shrink(buf.getvalue(), "image/jpeg", 500)
    im = Image.open(io.BytesIO(data))
    assert ctype == "image/jpeg" and im.width == 500 and len(data) < len(buf.getvalue())
