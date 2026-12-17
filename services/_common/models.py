from datetime import datetime, timezone
from decimal import Decimal
import uuid
from sqlalchemy import (
    Boolean,
    CHAR,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    TypeDecorator,
    text,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base


# DATETIME(6) en MariaDB: orden cronológico fiable de intentos y eventos del outbox.
PreciseDateTime = DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql", "mariadb")


def utcnow() -> datetime:
    """Retorna fecha/hora UTC naive compatible con DATETIME de MariaDB."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class UUIDType(TypeDecorator):
    """Tipo UUID portable respaldado por CHAR(36) en MariaDB y SQLite."""

    impl = CHAR(36)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return str(value)
        return str(uuid.UUID(str(value)))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return value
        return uuid.UUID(str(value))


class Role(Base):
    __tablename__ = "ROLES"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)

    users: Mapped[list["User"]] = relationship(back_populates="role")


class User(Base):
    __tablename__ = "USERS"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("ROLES.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    correo: Mapped[str] = mapped_column(String(180), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("1"))
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("1")
    )

    role: Mapped["Role"] = relationship(back_populates="users")
    orders: Mapped[list["Order"]] = relationship(back_populates="user")


class Category(Base):
    __tablename__ = "CATEGORIES"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    orden: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    activo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("1"))

    products: Mapped[list["Product"]] = relationship(back_populates="category")


class Product(Base):
    __tablename__ = "PRODUCTS"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("CATEGORIES.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    nombre: Mapped[str] = mapped_column(String(150), nullable=False)
    precio: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    disponible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("1"))

    category: Mapped["Category"] = relationship(back_populates="products")
    modifier_groups: Mapped[list["ProductModifierGroup"]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("precio >= 0", name="ck_products_precio_nonneg"),
    )


class ModifierGroup(Base):
    __tablename__ = "MODIFIER_GROUPS"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    nombre: Mapped[str] = mapped_column(String(100), nullable=False)
    minimo: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    maximo: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))

    products: Mapped[list["ProductModifierGroup"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )
    modifiers: Mapped[list["Modifier"]] = relationship(
        back_populates="group", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("minimo >= 0", name="ck_modifier_groups_minimo_nonneg"),
        CheckConstraint("maximo >= minimo", name="ck_modifier_groups_maximo_ge_minimo"),
    )


class ProductModifierGroup(Base):
    __tablename__ = "PRODUCT_MODIFIER_GROUPS"

    product_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("PRODUCTS.id", ondelete="CASCADE"), primary_key=True
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("MODIFIER_GROUPS.id", ondelete="CASCADE"), primary_key=True
    )

    product: Mapped["Product"] = relationship(back_populates="modifier_groups")
    group: Mapped["ModifierGroup"] = relationship(back_populates="products")


class Modifier(Base):
    __tablename__ = "MODIFIERS"

    id: Mapped[uuid.UUID] = mapped_column(UUIDType(), primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID] = mapped_column(
        UUIDType(), ForeignKey("MODIFIER_GROUPS.id", ondelete="CASCADE"), nullable=False, index=True
    )
    nombre: Mapped[str] = mapped_column(String(120), nullable=False)
    precio_extra: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00"), server_default=text("0.00")
    )

    group: Mapped["ModifierGroup"] = relationship(back_populates="modifiers")

    __table_args__ = (
        CheckConstraint("precio_extra >= 0", name="ck_modifiers_precio_extra_nonneg"),
    )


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
