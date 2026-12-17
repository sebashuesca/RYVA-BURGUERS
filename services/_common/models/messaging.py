"""Modelos de mensajería: outbox transaccional e intentos de notificación."""

from datetime import datetime
import uuid

from sqlalchemy import DateTime, ForeignKey, Index, JSON, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import Base
from .types import PreciseDateTime, UUIDType, utcnow


class OutboxEvent(Base):
    __tablename__ = "OUTBOX_EVENTS"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("ORDERS.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evento: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    procesado_en: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    creado_en: Mapped[datetime] = mapped_column(
        PreciseDateTime,
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP(6)"),
    )

    order: Mapped["Order"] = relationship(back_populates="outbox_events")
    attempts: Mapped[list["NotificationAttempt"]] = relationship(
        back_populates="event", cascade="all, delete-orphan"
    )

    __table_args__ = (
        # Permite al worker reclamar el pendiente más antiguo sin filesort ni bloquear de más.
        Index("ix_outbox_pending_fifo", "procesado_en", "creado_en"),
    )


class NotificationAttempt(Base):
    __tablename__ = "NOTIFICATION_ATTEMPTS"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("OUTBOX_EVENTS.id", ondelete="CASCADE"), nullable=False, index=True
    )
    canal: Mapped[str] = mapped_column(String(40), nullable=False)
    estado: Mapped[str] = mapped_column(String(32), nullable=False)
    detalle: Mapped[str | None] = mapped_column(Text, nullable=True)
    fecha: Mapped[datetime] = mapped_column(PreciseDateTime, nullable=False, default=utcnow)

    event: Mapped["OutboxEvent"] = relationship(back_populates="attempts")
