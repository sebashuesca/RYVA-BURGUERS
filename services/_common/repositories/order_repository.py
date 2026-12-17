"""Consultas de pedidos y pagos."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..domain.errors import NotFoundError
from ..models import Order, OrderItem, Payment


def _full_order_options():
    return (
        selectinload(Order.items).selectinload(OrderItem.modifiers),
        selectinload(Order.payments),
        selectinload(Order.status_history),
    )


def load_order_full(db: Session, order_id: uuid.UUID) -> Order | None:
    return db.scalar(select(Order).options(*_full_order_options()).where(Order.id == order_id))


def load_order_by_idempotency(db: Session, idempotency_key: str) -> Order | None:
    return db.scalar(
        select(Order).options(*_full_order_options()).where(Order.idempotency_key == idempotency_key)
    )


def get_order_for_update(db: Session, order_id: uuid.UUID) -> Order:
    """Bloquea la fila del pedido (SELECT ... FOR UPDATE) con items y pagos cargados."""
    order = db.scalar(
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.payments))
        .where(Order.id == order_id)
        .with_for_update()
    )
    if order is None:
        raise NotFoundError("Pedido no encontrado")
    return order


def get_payment_for_update(db: Session, payment_id: uuid.UUID) -> Payment:
    payment = db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
    if payment is None:
        raise NotFoundError("Pago no encontrado")
    return payment
