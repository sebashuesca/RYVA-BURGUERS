"""Vistas públicas de pedidos: sin dueño, clave de idempotencia, confirmador ni historial."""

from decimal import Decimal
import uuid

from pydantic import BaseModel, ConfigDict, Field

from _common.schemas import OrderItemOut


class PublicPaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    metodo: str
    estado: str
    monto: Decimal


class PublicOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    origen: str
    estado: str
    total: Decimal
    tiempo_estimado: int | None
    items: list[OrderItemOut] = Field(default_factory=list)
    payments: list[PublicPaymentOut] = Field(default_factory=list)


class OrderCreatedOut(PublicOrderOut):
    """Respuesta de `POST /orders`: el token de seguimiento solo viaja en el alta (201)."""

    tracking_token: str | None = None
