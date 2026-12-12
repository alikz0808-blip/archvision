from __future__ import annotations

import hashlib
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import UnidentifiedImageError
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import catalog_models  # noqa: F401 — регистрирует таблицы каталога до create_all
from .catalog_models import MLModel
from .catalog_service import apply_data_fixes, seed_catalog, sync_seed_objects
from .config import settings
from .db import SessionLocal, get_db
from .ml_service import MIN_SAMPLES, ML_DATA_VERSION, active_params, train_and_save, training_samples
from .models import AnalysisRun, Building, ClaimAssertion, Favorite, Media, User
from .pipeline import PIPELINE_VERSION, execute_run
from .report import photo_bytes_for, summary_pdf
from .routers import admin as admin_router
from .routers import assess_api as assess_router
from .routers import atlas_api as atlas_router
from .routers import catalog as catalog_router
from .routers import ml_api as ml_router
from .storage import media_bytes, prepare_upload
from .security import PERMISSIONS, current_user, hash_password, make_token, require, verify_password
from .seed import init_db
from .serialize import building_out, run_full, value_label
from .vocab import ATTRIBUTES, ROLE_LABELS, SOURCE_DEFAULTS

MAX_UPLOAD = 20 * 1024 * 1024
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        init_db(db)
        seed_catalog(db)  # пустая база заполняется каталогом из backend/app/showcase
        sync_seed_objects(db)  # новые объекты каталога из objects.json
        apply_data_fixes(db)  # точечные исправления данных в уже заполненной базе
        n = len(training_samples(db))
        active = db.scalar(select(MLModel).where(MLModel.active.is_(True)))
        if n >= MIN_SAMPLES and (not active or active.n_samples < n
                                 or (active.metrics or {}).get("data_version") != ML_DATA_VERSION):
            train_and_save(db, None)  # первая версия модели или переобучение на пополненном каталоге
    yield


app = FastAPI(title="ArchVision AI API", version=PIPELINE_VERSION, lifespan=lifespan,
              description="API платформы ArchVision AI (GASA Vision): каталог, анализ зданий, ML, админка.")
app.state.session_factory = SessionLocal


class HeadAsGet:
    """HEAD отвечает так же, как GET, но без тела. Мониторы доступности (UptimeRobot)
    проверяют сайт запросом HEAD, а маршруты FastAPI знают только GET и отдавали 405."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "HEAD":
            return await self.app(scope, receive, send)

        async def send_headers_only(message):
            if message["type"] == "http.response.body":
                if message.get("more_body"):
                    return
                message = {"type": "http.response.body", "body": b"", "more_body": False}
            await send(message)

        await self.app({**scope, "method": "GET"}, receive, send_headers_only)


app.add_middleware(HeadAsGet)
app.include_router(catalog_router.router, tags=["Каталог"])
app.include_router(admin_router.router, tags=["Админка"])
app.include_router(ml_router.router, tags=["ML"])
app.include_router(assess_router.router, tags=["Оценка зданий"])
app.include_router(atlas_router.router, tags=["Атлас"])

DB = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[User, Depends(current_user)]


# ---------------- Auth ----------------
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _email(v: str) -> str:
    v = v.strip().lower()
    if not EMAIL_RE.match(v) or len(v) > 255:
        raise ValueError("Некорректный email")
    return v


class RegisterIn(BaseModel):
    email: Annotated[str, AfterValidator(_email)]
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=200)
    role: Literal["student", "architect"]


class LoginIn(BaseModel):
    email: Annotated[str, AfterValidator(_email)]
    password: str


def _user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.global_role, "role_label": ROLE_LABELS[u.global_role],
            "permissions": sorted(PERMISSIONS.get(u.global_role, set()))}


def _admin_emails() -> set[str]:
    return {e.strip().lower() for e in settings.admin_emails.split(",") if e.strip()}


@app.post("/api/auth/register")
def register(body: RegisterIn, db: DB):
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "Такой email уже зарегистрирован")
    role = "admin" if body.email.lower() in _admin_emails() else body.role
    u = User(email=body.email.lower(), name=body.name.strip(), password_hash=hash_password(body.password),
             global_role=role)
    db.add(u)
    db.commit()
    return {"token": make_token(u), "user": _user_out(u)}


@app.post("/api/auth/login")
def login(body: LoginIn, db: DB):
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Неверный email или пароль")
    return {"token": make_token(u), "user": _user_out(u)}


@app.get("/api/me")
def me(user: CurrentUser):
    return _user_out(user)


# ---------------- Справочники ----------------
@app.get("/api/meta")
def meta():
    return {
        "attributes": {k: {"label": v[0], "kind": v[1], "options": v[2]} for k, v in ATTRIBUTES.items()},
        "sources": {k: {"title": t, "reliability": r} for k, (t, r) in SOURCE_DEFAULTS.items()},
        "pipeline_version": PIPELINE_VERSION,
    }


# ---------------- Объекты и прогоны ----------------
def _own_building(db: Session, user: User, building_id: int) -> Building:
    b = db.get(Building, building_id)
    if not b or b.owner_id != user.id:
        raise HTTPException(404, "Объект не найден")
    return b


def _new_run(db: Session, b: Building, user: User, mode: str, trigger: str) -> AnalysisRun:
    prev = b.runs[-1] if b.runs else None
    run = AnalysisRun(building_id=b.id, version=(prev.version + 1) if prev else 1, parent_run_id=prev.id if prev else None,
                      mode=mode, trigger=trigger, pipeline_version=PIPELINE_VERSION, created_by=user.id)
    db.add(run)
    db.commit()
    return run


@app.post("/api/buildings")
async def create_building(user: CurrentUser, db: DB, background: BackgroundTasks,
                          photo: UploadFile = File(...),
                          title: str = Form(""),
                          mode: Literal["express", "deep"] = Form("deep"),
                          lat: float | None = Form(None), lon: float | None = Form(None)):
    require(user, "analyze")
    if photo.content_type not in IMAGE_TYPES:
        raise HTTPException(415, "Нужно фото в формате JPEG, PNG или WebP")
    data = await photo.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Файл больше 20 МБ")
    if (lat is None) != (lon is None) or (lat is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180)):
        raise HTTPException(422, "Координаты указаны неверно")

    sha = hashlib.sha256(data).hexdigest()
    try:
        stored, ctype = prepare_upload(data, photo.content_type)
    except (UnidentifiedImageError, OSError):
        raise HTTPException(415, "Файл не похож на изображение")

    b = Building(owner_id=user.id, title=title.strip() or "Объект без названия", lat=lat, lon=lon,
                 location_source="manual" if lat is not None else None)
    db.add(b)
    db.flush()
    db.add(Media(building_id=b.id, kind="photo", storage_key=f"db:{uuid.uuid4().hex}", content_type=ctype,
                 sha256=sha, uploaded_by=user.id, data=stored))
    db.commit()
    run = _new_run(db, b, user, mode, "initial")
    background.add_task(execute_run, run.id, app.state.session_factory)
    db.refresh(b)
    return building_out(b)


@app.get("/api/buildings")
def list_buildings(user: CurrentUser, db: DB):
    favs = set(db.scalars(select(Favorite.building_id).where(Favorite.user_id == user.id)))
    rows = db.scalars(select(Building).where(Building.owner_id == user.id).order_by(Building.id.desc()))
    return [building_out(b, b.id in favs) for b in rows]


@app.get("/api/buildings/{building_id}")
def get_building(building_id: int, user: CurrentUser, db: DB):
    b = _own_building(db, user, building_id)
    fav = db.scalar(select(Favorite.id).where(Favorite.user_id == user.id, Favorite.building_id == b.id)) is not None
    assertions = db.scalars(select(ClaimAssertion).where(ClaimAssertion.building_id == b.id).order_by(ClaimAssertion.id))
    return {**building_out(b, fav),
            "assertions": [{"id": a.id, "attribute": a.attribute, "label": ATTRIBUTES[a.attribute][0], "value": a.value,
                            "value_label": value_label(a.attribute, a.value), "comment": a.comment,
                            "created_at": a.created_at} for a in assertions]}


@app.delete("/api/buildings/{building_id}", status_code=204)
def delete_building(building_id: int, user: CurrentUser, db: DB):
    b = _own_building(db, user, building_id)
    keys = [m.storage_key for m in b.media]
    db.delete(b)
    db.commit()
    for k in keys:  # старые записи хранили файл на диске
        if not k.startswith("db:"):
            (settings.storage_dir / k).unlink(missing_ok=True)
    return Response(status_code=204)


@app.get("/api/runs/{run_id}")
def get_run(run_id: int, user: CurrentUser, db: DB):
    run = db.get(AnalysisRun, run_id)
    if not run or run.building.owner_id != user.id:
        raise HTTPException(404, "Прогон не найден")
    return run_full(run)


@app.get("/api/runs/{run_id}/diff")
def diff_runs(run_id: int, to: int, user: CurrentUser, db: DB):
    a, b = db.get(AnalysisRun, run_id), db.get(AnalysisRun, to)
    if not a or not b or a.building_id != b.building_id or a.building.owner_id != user.id:
        raise HTTPException(404, "Прогоны не найдены")
    ca, cb = {c.attribute: c for c in a.claims}, {c.attribute: c for c in b.claims}
    rows = []
    for attr in sorted(set(ca) | set(cb), key=lambda k: list(ATTRIBUTES).index(k) if k in ATTRIBUTES else 99):
        x, y = ca.get(attr), cb.get(attr)
        if x and y and x.value == y.value and x.confidence == y.confidence and x.status == y.status:
            continue
        new_sources = sorted({e.source_kind for e in (y.evidence if y else [])} - {e.source_kind for e in (x.evidence if x else [])})
        rows.append({"attribute": attr, "label": ATTRIBUTES.get(attr, (attr,))[0],
                     "from": None if not x else {"value_label": value_label(attr, x.value), "confidence": x.confidence, "status": x.status},
                     "to": None if not y else {"value_label": value_label(attr, y.value), "confidence": y.confidence, "status": y.status},
                     "new_sources": new_sources})
    return {"from": a.version, "to": b.version, "from_confidence": a.overall_confidence,
            "to_confidence": b.overall_confidence, "changes": rows}


class AssertionIn(BaseModel):
    attribute: str
    value: str | int | float
    comment: str = Field("", max_length=500)


@app.post("/api/buildings/{building_id}/assertions")
def add_assertion(building_id: int, body: AssertionIn, user: CurrentUser, db: DB, background: BackgroundTasks):
    require(user, "assert")
    b = _own_building(db, user, building_id)
    spec = ATTRIBUTES.get(body.attribute)
    if not spec or body.attribute in ("location", "seismic_intensity"):
        raise HTTPException(422, "Этот атрибут нельзя указать вручную")
    _, kind, enum, _ = spec
    value = body.value
    if kind == "number":
        try:
            value = int(float(value))
        except (TypeError, ValueError):
            raise HTTPException(422, "Нужно число")
    elif enum and value not in enum:
        raise HTTPException(422, "Недопустимое значение")
    db.add(ClaimAssertion(building_id=b.id, attribute=body.attribute, value=value, asserted_by=user.id,
                          role_at_time=user.global_role, comment=body.comment.strip()))
    db.commit()
    db.refresh(b)
    last = b.runs[-1]
    run = _new_run(db, b, user, last.mode, "claim_asserted")
    background.add_task(execute_run, run.id, app.state.session_factory)
    return {"run_id": run.id, "version": run.version}


@app.post("/api/buildings/{building_id}/rerun")
def rerun(building_id: int, user: CurrentUser, db: DB, background: BackgroundTasks,
          mode: Literal["express", "deep"] | None = None):
    require(user, "analyze")
    b = _own_building(db, user, building_id)
    if b.runs and b.runs[-1].status in ("queued", "running"):
        raise HTTPException(409, "Прогон уже выполняется")
    run = _new_run(db, b, user, mode or (b.runs[-1].mode if b.runs else "deep"), "manual_rerun")
    background.add_task(execute_run, run.id, app.state.session_factory)
    return {"run_id": run.id, "version": run.version}


@app.put("/api/buildings/{building_id}/favorite", status_code=204)
def add_favorite(building_id: int, user: CurrentUser, db: DB):
    require(user, "favorite")
    b = _own_building(db, user, building_id)
    if not db.scalar(select(Favorite.id).where(Favorite.user_id == user.id, Favorite.building_id == b.id)):
        db.add(Favorite(user_id=user.id, building_id=b.id))
        db.commit()
    return Response(status_code=204)


@app.delete("/api/buildings/{building_id}/favorite", status_code=204)
def remove_favorite(building_id: int, user: CurrentUser, db: DB):
    f = db.scalar(select(Favorite).where(Favorite.user_id == user.id, Favorite.building_id == building_id))
    if f:
        db.delete(f)
        db.commit()
    return Response(status_code=204)


@app.get("/api/media/{media_id}")
def get_media(media_id: int, user: CurrentUser, db: DB):
    m = db.get(Media, media_id)
    if not m or m.building.owner_id != user.id:
        raise HTTPException(404, "Файл не найден")
    try:
        data = media_bytes(m)
    except FileNotFoundError:
        raise HTTPException(404, "Файл утерян")
    return Response(data, media_type=m.content_type, headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/runs/{run_id}/report.pdf")
def report(run_id: int, user: CurrentUser, db: DB):
    require(user, "export_summary")
    run = db.get(AnalysisRun, run_id)
    if not run or run.building.owner_id != user.id:
        raise HTTPException(404, "Прогон не найден")
    if run.status != "done":
        raise HTTPException(409, "Прогон ещё не завершён")
    pdf = summary_pdf(run.building, run, photo_bytes_for(run.building))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="archvision-{run.building_id}-v{run.version}.pdf"'})


# ---------------- Собранный фронтенд (если есть frontend/dist) ----------------
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = FRONTEND_DIST / path
        if path and f.is_file() and FRONTEND_DIST in f.resolve().parents:
            return FileResponse(f)
        # index.html не кешируем: после обновления сайта браузер сразу берёт новые скрипты
        return FileResponse(FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache"})
