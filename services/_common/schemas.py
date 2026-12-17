from datetime import datetime
from decimal import Decimal
from typing import Literal
import uuid
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class LoginIn(BaseModel):
    correo: EmailStr
    password: str = Field(min_length=1)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    user_id: uuid.UUID
    nombre: str
    must_change_password: bool


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nombre: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role_id: uuid.UUID
    role_nombre: str | None = None
    nombre: str
    correo: str
    activo: bool
    must_change_password: bool


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nombre: str
    orden: int
    activo: bool


class CatalogModifierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nombre: str
    precio_extra: Decimal


class CatalogModifierGroupOut(BaseModel):
    id: uuid.UUID
    nombre: str
    minimo: int
    maximo: int
    modifiers: list[CatalogModifierOut]


class CatalogProductOut(BaseModel):
    id: uuid.UUID
    nombre: str
    precio: Decimal
    disponible: bool
    modifier_groups: list[CatalogModifierGroupOut]


class CatalogCategoryOut(BaseModel):
    id: uuid.UUID
    nombre: str
    orden: int
    products: list[CatalogProductOut]


class ModifierSelectionIn(BaseModel):
    """Acepta selección por objeto ignorando precios enviados por el cliente."""

    model_config = ConfigDict(extra="ignore")

    modifier_id: uuid.UUID


class OrderItemCreateIn(BaseModel):
    """Item de pedido; ignora precios enviados por el cliente."""

    model_config = ConfigDict(extra="ignore")

    product_id: uuid.UUID
    cantidad: int = Field(ge=1, le=100)
    notas: str | None = Field(default=None, max_length=500)
    modifier_ids: list[uuid.UUID] = Field(default_factory=list)
    modifiers: list[ModifierSelectionIn] = Field(default_factory=list)


class OrderCreateIn(BaseModel):
    """Solicitud de pedido; el total y los montos se recalculan en servidor."""

    model_config = ConfigDict(extra="ignore")

    origen: Literal["WEB", "POS"] = "WEB"
    payment_method: Literal["CASH", "LOCAL_CARD", "TRANSFER"] = "CASH"
    tiempo_estimado: int | None = Field(default=None, ge=1, le=240)
    idempotency_key: str = Field(min_length=4, max_length=128)
    items: list[OrderItemCreateIn] = Field(min_length=1)


class OrderItemModifierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    modifier_id: uuid.UUID
    precio_snapshot: Decimal


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    nombre_snapshot: str
    precio_snapshot: Decimal
    cantidad: int
    notas: str | None
    modifiers: list[OrderItemModifierOut] = Field(default_factory=list)


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    metodo: str
    estado: str
    monto: Decimal
    confirmado_por: uuid.UUID | None
    confirmado_en: datetime | None


class OrderStatusHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    estado_anterior: str | None
    estado_nuevo: str
    actor_id: uuid.UUID | None
    fecha: datetime


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID | None
    origen: str
    estado: str
    total: Decimal
    tiempo_estimado: int | None
    idempotency_key: str
    items: list[OrderItemOut] = Field(default_factory=list)
    payments: list[PaymentOut] = Field(default_factory=list)
    status_history: list[OrderStatusHistoryOut] = Field(default_factory=list)
