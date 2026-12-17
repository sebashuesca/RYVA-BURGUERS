"""Consultas de la bandeja de pedidos para administración."""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from _common.models import Order, OrderItem

MAX_ORDERS_PAGE = 200


def list_orders(db: Session, *, estado: str | None, origen: str | None) -> list[Order]:
    stmt = select(Order).options(
        selectinload(Order.items).selectinload(OrderItem.modifiers),
        selectinload(Order.payments),
        selectinload(Order.status_history),
    )
    if estado:
        stmt = stmt.where(Order.estado == estado)
    if origen:
        stmt = stmt.where(Order.origen == origen)
    return list(db.scalars(stmt.limit(MAX_ORDERS_PAGE)))
