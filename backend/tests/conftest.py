import os
import sys
import tempfile
from pathlib import Path

# Окружение тестов задаётся до импорта приложения: движок БД создаётся при импорте.
_tmp = Path(tempfile.mkdtemp(prefix="archvision-test-"))
os.environ["ARCHVISION_DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["ARCHVISION_STORAGE_DIR"] = str(_tmp / "media")
os.environ["ARCHVISION_JWT_SECRET"] = "test-secret-test-secret-test-secret"
os.environ["ARCHVISION_OFFLINE"] = "1"
os.environ["ARCHVISION_ADMIN_EMAILS"] = "admin@example.com"
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c
