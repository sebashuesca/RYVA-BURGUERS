"""Modelos de pedidos: items, modificadores elegidos, pagos e historial de estados."""

from datetime import datetime
from decimal import Decimal
import uuid

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import Base
from .types import PreciseDateTime, UUIDType, utcnow


class Order(Base):
    __tablename__ = "ORDERS"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType(), ForeignKey("USERS.id", ondelete="SET NULL"), nullable=True, index=True
    )
    origen: Mapped[str] = mapped_column(
        Enum("WEB", "POS", name="order_origen_enum"), nullable=False
    )
    estado: Mapped[str] = mapped_column(
        Enum(
            "PENDING",
            "ACCEPTED",
            "PREPARING",
            "READY",
            "DELIVERED",
            "REJECTED",
            "CANCELLED",
            name="order_estado_enum",
        ),
        nullable=False,
        default="PENDING",
    )
    total: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    tiempo_estimado: Mapped[int | None] = mapped_column(Integer, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    # SHA-256 (hex) del token de seguimiento; el token en claro solo se entrega al crear el pedido.
    tracking_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    user: Mapped["User | None"] = relationship(back_populates="orders")
    items: Mapped[list["OrderItem"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    payments: Mapped[list["Payment"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    status_history: Mapped[list["OrderStatusHistory"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )
    outbox_events: Mapped[list["OutboxEvent"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("total >= 0", name="ck_orders_total_nonneg"),
        Index("ix_orders_estado", "estado"),
    )


class OrderItem(Base):
    __tablename__ = "ORDER_ITEMS"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("ORDERS.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("PRODUCTS.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    nombre_snapshot: Mapped[str] = mapped_column(String(150), nullable=False)
    precio_snapshot: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    cantidad: Mapped[int] = mapped_column(Integer, nullable=False)
    notas: Mapped[str | None] = mapped_column(Text, nullable=True)

    order: Mapped["Order"] = relationship(back_populates="items")
    product: Mapped["Product"] = relationship()
    modifiers: Mapped[list["OrderItemModifier"]] = relationship(
        back_populates="order_item", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("cantidad > 0", name="ck_order_items_cantidad_pos"),
        CheckConstraint("precio_snapshot >= 0", name="ck_order_items_precio_nonneg"),
    )


class OrderItemModifier(Base):
    __tablename__ = "ORDER_ITEM_MODIFIERS"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    order_item_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("ORDER_ITEMS.id", ondelete="CASCADE"), nullable=False, index=True
    )
    modifier_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("MODIFIERS.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    precio_snapshot: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    order_item: Mapped["OrderItem"] = relationship(back_populates="modifiers")
    modifier: Mapped["Modifier"] = relationship()

    __table_args__ = (
        CheckConstraint("precio_snapshot >= 0", name="ck_order_item_modifiers_precio_nonneg"),
    )


class Payment(Base):
    __tablename__ = "PAYMENTS"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("ORDERS.id", ondelete="CASCADE"), nullable=False, index=True
    )
    metodo: Mapped[str] = mapped_column(
        Enum("CASH", "LOCAL_CARD", "TRANSFER", name="payment_metodo_enum"), nullable=False
    )
    estado: Mapped[str] = mapped_column(
        Enum("PENDING", "DECLARED", "CONFIRMED", "REJECTED", name="payment_estado_enum"),
        nullable=False,
        default="PENDING",
    )
    monto: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    confirmado_por: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType(), ForeignKey("USERS.id", ondelete="SET NULL"), nullable=True, index=True
    )
    confirmado_en: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    order: Mapped["Order"] = relationship(back_populates="payments")
    confirmer: Mapped["User | None"] = relationship()

    __table_args__ = (
        CheckConstraint("monto > 0", name="ck_payments_monto_pos"),
    )


class OrderStatusHistory(Base):
    __tablename__ = "ORDER_STATUS_HISTORY"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("ORDERS.id", ondelete="CASCADE"), nullable=False, index=True
    )
    estado_anterior: Mapped[str | None] = mapped_column(String(32), nullable=True)
    estado_nuevo: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDType(), ForeignKey("USERS.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Microsegundos: el KDS ordena FIFO por la primera entrada a ACCEPTED.
    fecha: Mapped[datetime] = mapped_column(PreciseDateTime, nullable=False, default=utcnow)

    order: Mapped["Order"] = relationship(back_populates="status_history")
    actor: Mapped["User | None"] = relationship()

    __table_args__ = (
        Index("ix_order_status_history_order_estado", "order_id", "estado_nuevo"),
    )
