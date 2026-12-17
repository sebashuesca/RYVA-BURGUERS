"""Contratos HTTP del KDS."""

from datetime import datetime
from decimal import Decimal
import uuid

from pydantic import BaseModel


class KitchenItemOut(BaseModel):
    nombre: str
    cantidad: int
    notas: str | None
    modificadores: list[str]


class KitchenTicketOut(BaseModel):
    order_id: uuid.UUID
    origen: str
    estado: str
    total: Decimal
    tiempo_estimado: int | None
    aceptado_en: datetime | None
    items: list[KitchenItemOut]
