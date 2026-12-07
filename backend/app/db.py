import re
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


DEFAULT_SQLITE = type(settings).model_fields["database_url"].default
_PG_IN_TEXT = re.compile(r"postgres(?:ql)?(?:\+\w+)?://[^\s'\"]+")


def normalize_url(url: str) -> str:
    """Neon, Render и Supabase выдают строки вида postgres:// или postgresql://.
    SQLAlchemy по умолчанию берёт для них драйвер psycopg2, а у нас установлен psycopg 3.
    Строку часто копируют с лишним: пробелами, кавычками, целой командой `psql '…'`
    или `DATABASE_URL=…` — из такого текста достаём сам адрес."""
    url = (url or "").strip()
    found = _PG_IN_TEXT.search(url)
    if found:
        url = found.group(0)
    else:
        url = url.strip("'\"")
    if not url:
        return DEFAULT_SQLITE
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def _make_engine(url: str):
    url = normalize_url(url)
    kwargs: dict = {}
    if url.startswith("sqlite"):
        db_path = url.split("///", 1)[-1]
        if db_path and db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        # облачные базы закрывают простаивающие соединения — проверяем их перед использованием
        kwargs.update(pool_pre_ping=True, pool_recycle=280, pool_size=5, max_overflow=5)
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _fk_on(dbapi_conn, _):  # внешние ключи в SQLite выключены по умолчанию
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
    return eng


engine = _make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Iterator:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Колонки, добавленные после первой версии схемы. Alembic появится в v1.5;
# до тех пор create_all создаёт новые таблицы, а этот список докатывает новые колонки в старые.
ADDED_COLUMNS = [
    ("media", "data", {"sqlite": "BLOB", "postgresql": "BYTEA"}),
]


def upgrade_schema() -> list[str]:
    insp = inspect(engine)
    dialect = engine.dialect.name
    done = []
    with engine.begin() as conn:
        for table, column, types in ADDED_COLUMNS:
            if table in insp.get_table_names() and column not in {c["name"] for c in insp.get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {types.get(dialect, 'BLOB')}"))
                done.append(f"{table}.{column}")
    return done
