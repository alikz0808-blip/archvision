from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

import httpx

from ..config import settings


@dataclass
class Snapshot:
    source_kind: str
    url: str
    payload: dict
    license: str | None = None


@dataclass
class ModuleOutput:
    """Результат модуля. evidence — словари для fusion.EvidenceIn (сериализуемы, чтобы кешировать)."""
    status: str  # done | skipped | failed
    data: dict = field(default_factory=dict)
    evidence: list[dict] = field(default_factory=list)
    snapshots: list[Snapshot] = field(default_factory=list)
    note: str | None = None


def ev(attribute: str, value, source_kind: str, module: str, p: float, excerpt: str = "", snap: int | None = None) -> dict:
    return {"attribute": attribute, "value": value, "source_kind": source_kind, "module": module,
            "module_confidence": round(float(p), 3), "excerpt": excerpt, "snapshot_index": snap}


def input_hash(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def http_client() -> httpx.Client:
    return httpx.Client(timeout=settings.external_timeout_s, headers={"User-Agent": settings.http_user_agent},
                        follow_redirects=True)


def describe_http_error(e: httpx.HTTPError) -> str:
    if isinstance(e, httpx.HTTPStatusError):
        code = e.response.status_code
        if code == 429:
            return "ограничил частоту запросов (429): повторите позже или укажите контакт в ARCHVISION_HTTP_USER_AGENT"
        if code in (403,):
            return "отклонил запрос (403): проверьте ARCHVISION_HTTP_USER_AGENT"
        return f"ответил ошибкой {code}"
    if isinstance(e, httpx.TimeoutException):
        return "не ответил вовремя (таймаут)"
    return f"недоступен ({e.__class__.__name__})"


class OfflineError(RuntimeError):
    pass


def ensure_online() -> None:
    if settings.offline:
        raise OfflineError("внешние источники отключены (ARCHVISION_OFFLINE=1)")
