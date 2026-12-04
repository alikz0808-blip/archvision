import secrets
from pathlib import Path

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
# ANTHROPIC_API_KEY и прочие переменные из backend/.env становятся видны SDK (переменные окружения важнее файла)
load_dotenv(BACKEND_DIR / ".env", override=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_prefix="ARCHVISION_", extra="ignore")

    # SQLite для локальной разработки; для PostgreSQL: postgresql+psycopg://user:pass@host/db
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'archvision.db').as_posix()}"
    storage_dir: Path = BACKEND_DIR / "data" / "media"
    jwt_secret: str = ""
    jwt_ttl_hours: int = 72
    # email через запятую: такие пользователи при регистрации сразу получают роль «Администратор»
    admin_emails: str = ""
    # ключ Google Maps JavaScript API (ограничьте его по адресу сайта в Google Cloud Console); пусто — спутник Esri
    google_maps_key: str = ""

    # M1: Claude Vision. Ключ читается SDK из ANTHROPIC_API_KEY (без префикса ARCHVISION_).
    vision_model: str = "claude-opus-5-5"
    vision_effort: str = "medium"

    # Внешние открытые источники
    http_user_agent: str = "archvision-ai/0.1 (GASA Vision educational prototype)"
    nominatim_url: str = "https://nominatim.openstreetmap.org"
    overpass_url: str = "https://overpass-api.de/api/interpreter"
    wikidata_sparql_url: str = "https://query.wikidata.org/sparql"
    external_timeout_s: float = 20.0
    offline: bool = False  # True — не обращаться к внешним API (тесты, демо без сети)


settings = Settings()


def jwt_secret() -> str:
    """Секрет JWT: из окружения или из локального файла, созданного при первом запуске."""
    if settings.jwt_secret:
        return settings.jwt_secret
    path = BACKEND_DIR / "data" / ".jwt_secret"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(secrets.token_urlsafe(48), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()
