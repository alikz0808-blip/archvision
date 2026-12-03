"""Назначить роль пользователю: python backend/scripts/set_role.py email@example.com admin

Роли: student, architect, editor, admin. На сервере удобнее переменная ARCHVISION_ADMIN_EMAILS.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app  # noqa: E402,F401
from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import User  # noqa: E402
from app.seed import init_db  # noqa: E402
from app.vocab import ROLE_LABELS  # noqa: E402

if len(sys.argv) != 3 or sys.argv[2] not in ROLE_LABELS:
    sys.exit(__doc__)
with SessionLocal() as db:
    init_db(db)
    u = db.scalar(select(User).where(User.email == sys.argv[1].lower()))
    if not u:
        sys.exit(f"Пользователь {sys.argv[1]} не найден")
    u.global_role = sys.argv[2]
    db.commit()
    print(f"{u.email}: роль {ROLE_LABELS[u.global_role]}")
