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


class UserCreateIn(BaseModel):
    role_id: uuid.UUID
    nombre: str = Field(min_length=2, max_length=120)
    correo: EmailStr
    password: str = Field(min_length=8, max_length=128)
    activo: bool = True
    must_change_password: bool = True


class UserUpdateIn(BaseModel):
    role_id: uuid.UUID | None = None
    nombre: str | None = Field(default=None, min_length=2, max_length=120)
    activo: bool | None = None
    must_change_password: bool | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role_id: uuid.UUID
    role_nombre: str | None = None
    nombre: str
    correo: str
    activo: bool
    must_change_password: bool


class CategoryCreateIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=100)
    orden: int = 0
    activo: bool = True


class CategoryUpdateIn(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=100)
    orden: int | None = None
    activo: bool | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nombre: str
    orden: int
    activo: bool


class ProductCreateIn(BaseModel):
    category_id: uuid.UUID
    nombre: str = Field(min_length=1, max_length=150)
    precio: Decimal = Field(ge=Decimal("0.00"), decimal_places=2)
    disponible: bool = True


class ProductUpdateIn(BaseModel):
    category_id: uuid.UUID | None = None
    nombre: str | None = Field(default=None, min_length=1, max_length=150)
    precio: Decimal | None = Field(default=None, ge=Decimal("0.00"), decimal_places=2)
    disponible: bool | None = None


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category_id: uuid.UUID
    nombre: str
    precio: Decimal
    disponible: bool


class ModifierGroupCreateIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=100)
    minimo: int = Field(default=0, ge=0)
    maximo: int = Field(default=1, ge=0)


class ModifierGroupUpdateIn(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=100)
    minimo: int | None = Field(default=None, ge=0)
    maximo: int | None = Field(default=None, ge=0)


class ModifierGroupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nombre: str
    minimo: int
    maximo: int


class ModifierCreateIn(BaseModel):
    group_id: uuid.UUID
    nombre: str = Field(min_length=1, max_length=120)
    precio_extra: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"), decimal_places=2)


class ModifierUpdateIn(BaseModel):
    group_id: uuid.UUID | None = None
    nombre: str | None = Field(default=None, min_length=1, max_length=120)
    precio_extra: Decimal | None = Field(default=None, ge=Decimal("0.00"), decimal_places=2)


class ModifierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    group_id: uuid.UUID
    nombre: str
    precio_extra: Decimal


class ProductModifierGroupsAttachIn(BaseModel):
    group_ids: list[uuid.UUID]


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


class PaymentDecisionIn(BaseModel):
    target_order_status: Literal["ACCEPTED", "PREPARING"] | None = None


class ReportPaymentMethodSummary(BaseModel):
    metodo: str
    total_confirmado: Decimal
    cantidad: int


class ReportSummaryOut(BaseModel):
    pedidos_por_estado: dict[str, int]
    pedidos_por_origen: dict[str, int]
    totales_confirmados_por_metodo: list[ReportPaymentMethodSummary]
    total_confirmado_general: Decimal
