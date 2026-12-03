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
    if not db.scalar(select(SeismicZone.id).limit(1)):
        for place, lat, lon, rad, inten in DEMO_ZONES:
            db.add(SeismicZone(source_code="demo", place=place, lat=lat, lon=lon, radius_km=rad, intensity=inten,
                               reliability=SOURCE_DEFAULTS["seismic_demo"][1],
                               note="Демо-точка, не официальная карта ОСР"))
    db.commit()


def reliability_map(db: Session) -> dict[str, float]:
    return {s.kind: s.reliability for s in db.scalars(select(Source))}
