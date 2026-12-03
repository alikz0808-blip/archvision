"""Модель данных MVP (раздел 4 docs/architecture.md).

Упрощения MVP относительно документа:
- sites объединены с buildings (lat/lon/адрес/osm_id прямо в здании);
- геометрия хранится как числа/JSON, а не PostGIS — под SQLite. При переходе на PostgreSQL
  поля lat/lon заменяются на geometry(Point) без изменения остальной схемы.
"""
from datetime import datetime, timezone

from sqlalchemy import (JSON, CheckConstraint, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, deferred, mapped_column, relationship

from .db import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))
    global_role: Mapped[str] = mapped_column(String(32))  # student | architect (MVP)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Building(Base):
    __tablename__ = "buildings"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(255))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    location_source: Mapped[str | None] = mapped_column(String(32))  # exif | manual
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    media: Mapped[list["Media"]] = relationship(back_populates="building", cascade="all, delete-orphan")
    runs: Mapped[list["AnalysisRun"]] = relationship(back_populates="building", cascade="all, delete-orphan",
                                                     order_by="AnalysisRun.version")


class Media(Base):
    __tablename__ = "media"
    id: Mapped[int] = mapped_column(primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="photo")  # photo | drawing (v1.5)
    storage_key: Mapped[str] = mapped_column(String(512))  # для старых записей — файл на диске
    content_type: Mapped[str] = mapped_column(String(64))
    # Байты файла в самой БД: на облачном хостинге диск сервера очищается при перезапуске.
    # deferred — чтобы списки объектов не тянули из базы мегабайты фото.
    data: Mapped[bytes | None] = deferred(mapped_column(LargeBinary, nullable=True))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    exif: Mapped[dict] = mapped_column(JSON, default=dict)
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    building: Mapped[Building] = relationship(back_populates="media")


class AnalysisRun(Base):
    """Неизменяемый прогон анализа. Новые данные создают новую версию (D2)."""
    __tablename__ = "analysis_runs"
    __table_args__ = (UniqueConstraint("building_id", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    parent_run_id: Mapped[int | None] = mapped_column(ForeignKey("analysis_runs.id"))
    mode: Mapped[str] = mapped_column(String(16))  # express | deep
    trigger: Mapped[str] = mapped_column(String(32))  # initial | claim_asserted | manual_rerun
    pipeline_version: Mapped[str] = mapped_column(String(16))
    model_versions: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued | running | done | failed
    overall_confidence: Mapped[float | None] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    building: Mapped[Building] = relationship(back_populates="runs")
    modules: Mapped[list["ModuleResult"]] = relationship(cascade="all, delete-orphan", order_by="ModuleResult.id")
    claims: Mapped[list["Claim"]] = relationship(cascade="all, delete-orphan", order_by="Claim.id")
    risk: Mapped["RiskAssessment | None"] = relationship(cascade="all, delete-orphan", uselist=False)


class ModuleResult(Base):
    __tablename__ = "module_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), index=True)
    module: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16))  # done | skipped | failed | cached
    input_hash: Mapped[str] = mapped_column(String(64))
    output: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)


class Source(Base):
    """Справочник источников и их весов надёжности r_s (раздел 3.3)."""
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), unique=True)
    title: Mapped[str] = mapped_column(String(128))
    reliability: Mapped[float] = mapped_column(Float)


class SourceSnapshot(Base):
    """Снимок ответа внешнего источника на дату — попадает в доказательства."""
    __tablename__ = "source_snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_kind: Mapped[str] = mapped_column(String(32))
    url: Mapped[str] = mapped_column(Text)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    license: Mapped[str | None] = mapped_column(String(64))


class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), index=True)
    attribute: Mapped[str] = mapped_column(String(64))
    value: Mapped[object] = mapped_column(JSON)
    alternatives: Mapped[list] = mapped_column(JSON, default=list)  # другие значения и их conf (для конфликтов)
    confidence: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16))  # fact | hypothesis | conflict | verified | rejected
    explanation: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[list["Evidence"]] = relationship(cascade="all, delete-orphan", order_by="Evidence.id")


class Evidence(Base):
    __tablename__ = "evidence"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    source_kind: Mapped[str] = mapped_column(String(32))
    module: Mapped[str] = mapped_column(String(8))
    value: Mapped[object] = mapped_column(JSON)
    module_confidence: Mapped[float] = mapped_column(Float)
    weight: Mapped[float] = mapped_column(Float)
    excerpt: Mapped[str] = mapped_column(Text, default="")
    snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("source_snapshots.id"))


class ClaimAssertion(Base):
    """Ручное утверждение пользователя. Переносится в каждый новый прогон как свидетельство."""
    __tablename__ = "claim_assertions"
    id: Mapped[int] = mapped_column(primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"), index=True)
    attribute: Mapped[str] = mapped_column(String(64))
    value: Mapped[object] = mapped_column(JSON)
    asserted_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    role_at_time: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(16), default="assert")
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class SeismicZone(Base):
    """Опорные точки сейсмичности. В MVP — точка + радиус; в PostgreSQL — MULTIPOLYGON карты ОСР."""
    __tablename__ = "seismic_zones"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_code: Mapped[str] = mapped_column(String(64))
    place: Mapped[str] = mapped_column(String(128))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    radius_km: Mapped[float] = mapped_column(Float)
    intensity: Mapped[int] = mapped_column(Integer)
    reliability: Mapped[float] = mapped_column(Float)
    note: Mapped[str] = mapped_column(Text, default="")


class RiskAssessment(Base):
    __tablename__ = "risk_assessments"
    __table_args__ = (CheckConstraint("status = 'screening'", name="risk_is_screening_only"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), unique=True)
    hazard: Mapped[dict] = mapped_column(JSON, default=dict)
    vulnerability_class: Mapped[str | None] = mapped_column(String(4))
    risk_tier: Mapped[str] = mapped_column(String(24))  # low | moderate | elevated | high | insufficient_data
    confidence: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), default="screening")
    disclaimer_version: Mapped[str] = mapped_column(String(16), default="2026-12")
    missing: Mapped[list] = mapped_column(JSON, default=list)
    factors: Mapped[list["RiskFactor"]] = relationship(cascade="all, delete-orphan", order_by="RiskFactor.id")


class RiskFactor(Base):
    __tablename__ = "risk_factors"
    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(ForeignKey("risk_assessments.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(32))
    severity: Mapped[int] = mapped_column(Integer)
    attribute: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(Text, default="")


class Favorite(Base):
    __tablename__ = "favorites"
    __table_args__ = (UniqueConstraint("user_id", "building_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="CASCADE"))
