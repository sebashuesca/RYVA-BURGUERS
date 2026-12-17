"""Consultas de pedidos para la API pública (404 de dominio si no existen)."""

import uuid

from sqlalchemy.orm import Session

from ..domain.errors import NotFoundError
from ..models import Order
from ..repositories.order_repository import load_order_by_idempotency, load_order_full

ORDER_NOT_FOUND = "Pedido no encontrado"


def get_order(db: Session, order_id: uuid.UUID) -> Order:
    order = load_order_full(db, order_id)
    if order is None:
        raise NotFoundError(ORDER_NOT_FOUND)
    return order


def get_order_by_idempotency(db: Session, idempotency_key: str) -> Order:
    order = load_order_by_idempotency(db, idempotency_key)
    if order is None:
        raise NotFoundError(ORDER_NOT_FOUND)
    return order
