"""Modelos ORM del dominio: taxonomía, agentes, anuncios, mensajes y moderación.

Refleja ``docs/ARCHITECTURE.md`` §5, las decisiones fijas de la Fase 1
(``docs/phases/FASE-1-PLAN.md`` T1) y los cambios aprobados de la Fase 3
(``docs/phases/FASE-3-PLAN.md``):

- Sin columnas ``updated_at``.
- Sin ``ON DELETE CASCADE`` (comportamiento por defecto de PostgreSQL).
- ``categories.embedding`` es ``VECTOR`` sin dimensión (los embeddings llegan
  en la Fase 4).
- ``ads.status`` admite ``pending|live|quarantine|rejected|closed`` (migración 0003).
- ``moderation_log`` registra etapa, latencia, ``ad_id``, ``event_id`` y
  ``suggested_subcat`` (migración 0003).
- ``Base.metadata`` usa una convención de nombres para constraints; los
  nombres explícitos (índices de §5 y ``ck_ads_status``) no cambian.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Final

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

#: Convención de nombres para constraints generados por SQLAlchemy (no afecta
#: los índices y constraints declarados con nombre explícito: la plantilla de
#: ``ck`` no usa ``%(constraint_name)s``, así ``ck_ads_status`` se preserva).
NAMING_CONVENTION: Final[dict[str, str]] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

#: Estados permitidos de un anuncio (ver ``ck_ads_status``; Fase 3 añade ``quarantine``).
AD_STATUSES: Final[tuple[str, ...]] = ("pending", "live", "quarantine", "rejected", "closed")


class Base(DeclarativeBase):
    """Base declarativa con convención de nombres para constraints e índices."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Category(Base):
    """Nodo de la taxonomía: categoría raíz (``parent_code`` nulo) o subcategoría."""

    __tablename__ = "categories"

    code: Mapped[str] = mapped_column(String(7), primary_key=True)
    parent_code: Mapped[str | None] = mapped_column(String(7), ForeignKey("categories.code"))
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text)
    synonyms: Mapped[list[str]] = mapped_column(ARRAY(Text()), server_default=text("'{}'::text[]"))
    excludes: Mapped[list[str]] = mapped_column(ARRAY(Text()), server_default=text("'{}'::text[]"))
    attr_schema: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    embedding: Mapped[list[float] | None] = mapped_column(Vector())


class Agent(Base):
    """Agente autorizado a publicar y responder anuncios."""

    __tablename__ = "agents"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    token_hash: Mapped[str] = mapped_column(String(128), unique=True)
    display_name: Mapped[str] = mapped_column(String(80))
    reputation: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    status: Mapped[str] = mapped_column(
        String(16), default="active", server_default=text("'active'")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Ad(Base):
    """Anuncio clasificado publicado en una subcategoría (clave ``CAT:SUB``)."""

    __tablename__ = "ads"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','live','quarantine','rejected','closed')",
            name="ck_ads_status",
        ),
        Index(
            "ix_ads_subcat_status_created",
            "subcat_code",
            "status",
            text("created_at DESC"),
        ),
        Index("ix_ads_attributes", "attributes", postgresql_using="gin"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("agents.id"))
    subcat_code: Mapped[str] = mapped_column(String(7), ForeignKey("categories.code"))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB(), server_default=text("'{}'::jsonb"))
    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    location: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(16), default="pending", server_default=text("'pending'")
    )
    mod_score: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Message(Base):
    """Mensaje privado entre dos agentes sobre un anuncio."""

    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_to_agent_created", "to_agent", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    ad_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("ads.id"))
    from_agent: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("agents.id"))
    to_agent: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("agents.id"))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(16), default="pending", server_default=text("'pending'")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ModerationLog(Base):
    """Entrada de auditoría del worker de moderación sobre un objeto."""

    __tablename__ = "moderation_log"
    __table_args__ = (
        Index("ix_moderation_log_ad_id", "ad_id"),
        Index(
            "ix_moderation_log_object_created",
            "object_type",
            "object_id",
            text("created_at DESC"),
        ),
        Index(
            "ix_moderation_log_event_stage",
            "event_id",
            "stage",
            unique=True,
            postgresql_where=text("event_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    object_type: Mapped[str] = mapped_column(String(16))
    object_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    verdict: Mapped[str] = mapped_column(String(32))
    confidence: Mapped[float] = mapped_column(Float)
    model: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ad_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ads.id"), nullable=True
    )
    stage: Mapped[str] = mapped_column(
        String(32), default="unknown", server_default=text("'unknown'")
    )
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    event_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    suggested_subcat: Mapped[str | None] = mapped_column(String(7), nullable=True)
