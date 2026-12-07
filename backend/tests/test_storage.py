import io

from PIL import Image
from sqlalchemy import create_engine, inspect, text

from app import db as dbmod
from app.config import settings
from app.db import normalize_url
from app.pipeline.m0_ingest import read_exif
from app.storage import prepare_upload
from tests.test_api_flow import auth, jpeg_with_gps


def big_jpeg_with_gps() -> bytes:
    small = Image.open(io.BytesIO(jpeg_with_gps()))
    exif = small.getexif()
    exif.get_ifd(0x8825)
    img = Image.effect_noise((4000, 3000), 60).convert("RGB")  # «шумный» кадр, чтобы файл был тяжёлым
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=95, exif=exif)
    return buf.getvalue()


def test_normalize_url_for_cloud_postgres():
    assert normalize_url("postgres://u:p@h/db?sslmode=require") == "postgresql+psycopg://u:p@h/db?sslmode=require"
    assert normalize_url("postgresql://u:p@h/db").startswith("postgresql+psycopg://")
    assert normalize_url("sqlite:///x.db") == "sqlite:///x.db"


def test_normalize_url_tolerates_copy_paste_noise():
    clean = "postgresql+psycopg://u:p@ep-x.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    raw = clean.replace("postgresql+psycopg", "postgresql")
    for pasted in (f"  {raw}\n", f"'{raw}'", f"psql '{raw}'", f"DATABASE_URL={raw}", f'"{raw}"'):
        assert normalize_url(pasted) == clean, pasted
    assert normalize_url("   ").startswith("sqlite:///")


def test_large_upload_is_shrunk_but_keeps_gps():
    raw = big_jpeg_with_gps()
    out, ctype = prepare_upload(raw, "image/jpeg")
    assert ctype == "image/jpeg" and len(out) < len(raw)
    with Image.open(io.BytesIO(out)) as im:
        assert max(im.size) <= 2560
    gps = read_exif(out)["gps"]
    assert abs(gps["lat"] - 43.2381) < 1e-3 and abs(gps["lon"] - 76.8892) < 1e-3


def test_photo_is_stored_in_database_not_on_disk(client):
    h = auth(client, "storage@example.com", "architect")
    before = set(settings.storage_dir.glob("*")) if settings.storage_dir.exists() else set()
    b = client.post("/api/buildings", headers=h, files={"photo": ("p.jpg", jpeg_with_gps(), "image/jpeg")}).json()
    after = set(settings.storage_dir.glob("*")) if settings.storage_dir.exists() else set()
    assert after == before
    img = client.get(f"/api/media/{b['photo_id']}", headers=h)
    assert img.status_code == 200 and img.content[:2] == b"\xff\xd8"
    run = client.get(f"/api/runs/{b['latest_run']['id']}", headers=h).json()
    assert any(c["attribute"] == "location" for c in run["claims"])  # M0 прочитал GPS из байтов в БД
    assert client.get(f"/api/runs/{run['id']}/report.pdf", headers=h).content[:4] == b"%PDF"


def test_bad_image_rejected(client):
    h = auth(client, "badimg@example.com", "architect")
    r = client.post("/api/buildings", headers=h, files={"photo": ("x.jpg", b"not an image", "image/jpeg")})
    assert r.status_code == 415


def test_upgrade_schema_adds_column_to_old_table(tmp_path, monkeypatch):
    eng = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE media (id INTEGER PRIMARY KEY, storage_key TEXT)"))
    monkeypatch.setattr(dbmod, "engine", eng)
    assert dbmod.upgrade_schema() == ["media.data"]
    assert "data" in {c["name"] for c in inspect(eng).get_columns("media")}
    assert dbmod.upgrade_schema() == []  # повторный запуск ничего не ломает
