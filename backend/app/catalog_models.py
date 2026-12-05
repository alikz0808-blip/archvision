"""Каталог архитектурных объектов в БД: то, откуда сайт берёт информацию и куда редакторы её добавляют.

Схема (связи):
  catalog_objects ──< catalog_photos            (фото и планы с авторством и лицензией)
        │ ├──< object_architects >── architects
        │ ├──< object_styles     >── styles
        │ ├──1 site_plans                       (окружение OSM для генплана)
        │ ├──< suggestions                      (правки пользователей на модерации)
        │ └──< collection_items  >── collections (подборки пользователей)
  audit_log      — кто, когда и что менял
  ml_models      — версии обученной модели с метриками
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Table, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, deferred, mapped_column, relationship

from .db import Base
from .models import now

object_architects = Table(
    "object_architects", Base.metadata,
    Column("object_id", ForeignKey("catalog_objects.id", ondelete="CASCADE"), primary_key=True),
    Column("architect_id", ForeignKey("architects.id", ondelete="CASCADE"), primary_key=True),
)
object_styles = Table(
    "object_styles", Base.metadata,
    Column("object_id", ForeignKey("catalog_objects.id", ondelete="CASCADE"), primary_key=True),
    Column("style_id", ForeignKey("styles.id", ondelete="CASCADE"), primary_key=True),
)


class Architect(Base):
    __tablename__ = "architects"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    qid: Mapped[str | None] = mapped_column(String(32))
    objects: Mapped[list["CatalogObject"]] = relationship(secondary=object_architects, back_populates="architects")


class Style(Base):
    __tablename__ = "styles"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    objects: Mapped[list["CatalogObject"]] = relationship(secondary=object_styles, back_populates="styles")


class CatalogObject(Base):
    __tablename__ = "catalog_objects"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    qid: Mapped[str | None] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(16), default="published")  # published | draft
    name_ru: Mapped[str] = mapped_column(String(255))
    name_full_ru: Mapped[str | None] = mapped_column(String(400))
    name_en: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(120))
    country: Mapped[str | None] = mapped_column(String(120), index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    year: Mapped[int | None] = mapped_column(Integer, index=True)
    height_m: Mapped[float | None] = mapped_column(Float)
    floors: Mapped[int | None] = mapped_column(Integer)
    structural_system: Mapped[str | None] = mapped_column(String(32), index=True)
    structural_note: Mapped[str | None] = mapped_column(Text)
    building_type: Mapped[str | None] = mapped_column(String(32))
    materials: Mapped[list] = mapped_column(JSON, default=list)
    heritage: Mapped[list] = mapped_column(JSON, default=list)
    instance_of: Mapped[list] = mapped_column(JSON, default=list)
    extract_ru: Mapped[str | None] = mapped_column(Text)
    wiki_ru: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[list] = mapped_column(JSON, default=list)
    # откуда взято значение поля: {"architects": "wikidata" | "editor", ...} — для честной доказательной базы
    field_sources: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    architects: Mapped[list[Architect]] = relationship(secondary=object_architects, back_populates="objects", lazy="selectin")
    styles: Mapped[list[Style]] = relationship(secondary=object_styles, back_populates="objects", lazy="selectin")
    photos: Mapped[list["CatalogPhoto"]] = relationship(cascade="all, delete-orphan", order_by="CatalogPhoto.position",
                                                        lazy="selectin")
    site_plan: Mapped["SitePlan | None"] = relationship(cascade="all, delete-orphan", uselist=False)


class CatalogPhoto(Base):
    __tablename__ = "catalog_photos"
    id: Mapped[int] = mapped_column(primary_key=True)
    object_id: Mapped[int] = mapped_column(ForeignKey("catalog_objects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="photo")  # photo | plan
    file: Mapped[str | None] = mapped_column(String(300))
    url: Mapped[str] = mapped_column(String(800))
    page: Mapped[str | None] = mapped_column(String(800))
    author: Mapped[str | None] = mapped_column(String(300))
    license: Mapped[str | None] = mapped_column(String(100))
    license_url: Mapped[str | None] = mapped_column(String(300))
    w: Mapped[int | None] = mapped_column(Integer)
    h: Mapped[int | None] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, default=0)


class SitePlan(Base):
    __tablename__ = "site_plans"
    object_id: Mapped[int] = mapped_column(ForeignKey("catalog_objects.id", ondelete="CASCADE"), primary_key=True)
    data: Mapped[dict] = deferred(mapped_column(JSON))
    retrieved: Mapped[str | None] = mapped_column(String(32))
    features: Mapped[int] = mapped_column(Integer, default=0)


class Suggestion(Base):
    __tablename__ = "suggestions"
    id: Mapped[int] = mapped_column(primary_key=True)
    object_id: Mapped[int] = mapped_column(ForeignKey("catalog_objects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    field: Mapped[str] = mapped_column(String(48))
    value: Mapped[object] = mapped_column(JSON)
    comment: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | approved | rejected
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    review_comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    object: Mapped[CatalogObject] = relationship()


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(48))
    entity: Mapped[str] = mapped_column(String(48))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class Collection(Base):
    __tablename__ = "collections"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    is_public: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    items: Mapped[list["CollectionItem"]] = relationship(cascade="all, delete-orphan", order_by="CollectionItem.added_at",
                                                         lazy="selectin")


class CollectionItem(Base):
    __tablename__ = "collection_items"
    __table_args__ = (UniqueConstraint("collection_id", "object_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    collection_id: Mapped[int] = mapped_column(ForeignKey("collections.id", ondelete="CASCADE"), index=True)
    object_id: Mapped[int] = mapped_column(ForeignKey("catalog_objects.id", ondelete="CASCADE"))
    note: Mapped[str] = mapped_column(Text, default="")
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    object: Mapped[CatalogObject] = relationship(lazy="selectin")


class MLModel(Base):
    __tablename__ = "ml_models"
    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(Integer, unique=True)
    algorithm: Mapped[str] = mapped_column(String(48))
    target: Mapped[str] = mapped_column(String(48))
    features: Mapped[list] = mapped_column(JSON)
    params: Mapped[dict] = deferred(mapped_column(JSON))   # веса, нормировка, обучающие векторы
    metrics: Mapped[dict] = mapped_column(JSON)
    n_samples: Mapped[int] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    trained_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class BuildingAssessment(Base):
    """Оценка конкретного здания города: по клику на карте (source=click) или массово для атласа (source=atlas)."""
    __tablename__ = "building_assessments"
    id: Mapped[int] = mapped_column(primary_key=True)
    osm_id: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    lat: Mapped[float] = mapped_column(Float, index=True)
    lon: Mapped[float] = mapped_column(Float, index=True)
    name: Mapped[str | None] = mapped_column(String(300))
    address: Mapped[str | None] = mapped_column(String(400))
    district: Mapped[str | None] = mapped_column(String(120), index=True)
    levels: Mapped[float | None] = mapped_column(Float)
    height_m: Mapped[float | None] = mapped_column(Float)
    year: Mapped[int | None] = mapped_column(Integer)
    area_m2: Mapped[float | None] = mapped_column(Float)
    group: Mapped[str | None] = mapped_column(String(16))
    vulnerability_class: Mapped[str | None] = mapped_column(String(4))
    tier: Mapped[str] = mapped_column(String(24), index=True)
    risk_index: Mapped[int | None] = mapped_column(Integer)
    confidence: Mapped[float] = mapped_column(Float, default=0)
    source: Mapped[str] = mapped_column(String(16), default="click")
    result: Mapped[dict] = deferred(mapped_column(JSON, default=dict))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class PhotoCache(Base):
    """Копии фото Wikimedia Commons на своём сервере: Wikimedia ограничивает горячие ссылки (HTTP 429)."""
    __tablename__ = "photo_cache"
    key: Mapped[str] = mapped_column(String(400), primary_key=True)  # "<ширина>/<имя файла>"
    content_type: Mapped[str] = mapped_column(String(60))
    data: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    size: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
