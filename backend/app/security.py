import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import jwt_secret, settings
from .db import get_db
from .models import User

PBKDF2_ITER = 390_000
bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITER)
    return f"pbkdf2_sha256${PBKDF2_ITER}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt, dk = stored.split("$")
        test = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iters))
        return hmac.compare_digest(test.hex(), dk)
    except ValueError:
        return False


def make_token(user: User) -> str:
    exp = datetime.now(timezone.utc) + timedelta(hours=settings.jwt_ttl_hours)
    return jwt.encode({"sub": str(user.id), "role": user.global_role, "exp": exp}, jwt_secret(), algorithm="HS256")


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not cred:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Нужен вход")
    try:
        payload = jwt.decode(cred.credentials, jwt_secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Сессия истекла, войдите снова")
    user = db.get(User, int(payload["sub"]))
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Пользователь не найден")
    return user


_BASE = {"analyze", "favorite", "export_summary", "suggest", "collections"}
PERMISSIONS = {
    "student": _BASE,
    "architect": _BASE | {"assert"},
    "editor": _BASE | {"assert", "catalog_edit", "moderate", "ml_train", "zones_edit"},
    "admin": _BASE | {"assert", "catalog_edit", "moderate", "ml_train", "zones_edit", "users_manage"},
}


def can(user: User | None, perm: str) -> bool:
    return bool(user) and perm in PERMISSIONS.get(user.global_role, set())


def optional_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User | None:
    if not cred:
        return None
    try:
        payload = jwt.decode(cred.credentials, jwt_secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    return db.get(User, int(payload["sub"]))


def require(user: User, perm: str) -> None:
    if perm not in PERMISSIONS.get(user.global_role, set()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Недоступно для вашей роли")
