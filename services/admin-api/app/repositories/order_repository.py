"""Consultas de la bandeja de pedidos para administración."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from _common.models import Order, OrderItem, OrderStatusHistory

MAX_ORDERS_PAGE = 200


def list_orders(db: Session, *, estado: str | None, origen: str | None) -> list[Order]:
    """Del más nuevo al más antiguo: el tope de la página recorta los antiguos."""
    # ORDERS no guarda fecha: la de creación es la primera del historial.
    created_at = (
        select(func.min(OrderStatusHistory.fecha))
        .where(OrderStatusHistory.order_id == Order.id)
        .correlate(Order)
        .scalar_subquery()
    )
    stmt = select(Order).options(
        selectinload(Order.items).selectinload(OrderItem.modifiers),
        selectinload(Order.payments),
        selectinload(Order.status_history),
    )
    if estado:
        stmt = stmt.where(Order.estado == estado)
    if origen:
        stmt = stmt.where(Order.origen == origen)
    return list(db.scalars(stmt.order_by(created_at.desc(), Order.id).limit(MAX_ORDERS_PAGE)))
