from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Base, engine, upgrade_schema
from .models import SeismicZone, Source
from .vocab import SOURCE_DEFAULTS

# ВНИМАНИЕ: это НЕ официальная карта сейсмического районирования.
# Демо-точки для разработки: агломерация Алматы, которая повсеместно относится к зоне 9 баллов.
# Для реальной работы таблицу заменяют полигонами карты ОСР из действующего СП РК
# (source_code = "sp_rk_osr", reliability 0.9). Пока данных нет — M5 честно пишет «опасность не определена».
DEMO_ZONES = [
    ("Алматы", 43.2389, 76.8897, 25, 9),
    ("Талгар", 43.3033, 77.2400, 12, 9),
    ("Каскелен", 43.2000, 76.6200, 10, 9),
    ("Есик", 43.3561, 77.4528, 10, 9),
    ("Астана", 51.1282, 71.4306, 30, 6),
    # Япония и Китай — ориентировочная интенсивность по картам сейсмической опасности (GSHAP), тоже демо
    ("Токио", 35.6812, 139.7671, 60, 9), ("Киото", 35.0116, 135.7681, 30, 8), ("Осака", 34.6937, 135.5023, 30, 8),
    ("Нара (Икаруга)", 34.6500, 135.7900, 25, 8), ("Химэдзи", 34.8394, 134.6939, 20, 8),
    ("Мацумото", 36.2381, 137.9720, 25, 8), ("Хиросима", 34.3853, 132.4553, 25, 7),
    ("Пекин", 39.9042, 116.4074, 50, 8), ("Инсянь", 39.5650, 113.1840, 30, 8), ("Сиань", 34.3416, 108.9398, 35, 8),
    ("Шанхай", 31.2304, 121.4737, 50, 7),
    ("Стамбул", 41.0082, 28.9784, 40, 9), ("Бам", 29.1060, 58.3570, 20, 9),
]


def init_db(db: Session) -> None:
    Base.metadata.create_all(engine)
    upgrade_schema()
    # Пока нет админки, веса синхронизируются со справочником в коде при каждом запуске
    existing = {s.kind: s for s in db.scalars(select(Source))}
    for kind, (title, r) in SOURCE_DEFAULTS.items():
        if kind in existing:
            existing[kind].title, existing[kind].reliability = title, r
        else:
            db.add(Source(kind=kind, title=title, reliability=r))
    have = set(db.scalars(select(SeismicZone.place).where(SeismicZone.source_code == "demo")))
    for place, lat, lon, rad, inten in DEMO_ZONES:
        if place not in have:  # новые демо-точки добавляются и в уже заполненную базу
            db.add(SeismicZone(source_code="demo", place=place, lat=lat, lon=lon, radius_km=rad, intensity=inten,
                               reliability=SOURCE_DEFAULTS["seismic_demo"][1],
                               note="Демо-точка, не официальная карта ОСР"))
    db.commit()


def reliability_map(db: Session) -> dict[str, float]:
    return {s.kind: s.reliability for s in db.scalars(select(Source))}
