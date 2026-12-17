"""Consultas del KDS: solo pedidos listos para cocinar, en orden de aceptación."""

from datetime import datetime
import uuid

from sqlalchemy import Select, and_, exists, func, select
from sqlalchemy.orm import Session, selectinload

from _common.models import Order, OrderItem, OrderItemModifier, OrderStatusHistory, Payment

QUEUE_STATES = ("ACCEPTED", "PREPARING", "READY")


def _ticket_query() -> Select:
    # Instante de la primera entrada a ACCEPTED: un ticket sin aceptación auditada no existe para cocina.
    accepted = (
        select(OrderStatusHistory.order_id, func.min(OrderStatusHistory.fecha).label("aceptado_en"))
        .where(OrderStatusHistory.estado_nuevo == "ACCEPTED")
        .group_by(OrderStatusHistory.order_id)
        .subquery()
    )
    # Regla P0 (defensa en profundidad): un TRANSFER no confirmado nunca llega a cocina.
    unconfirmed_transfer = exists().where(
        and_(Payment.order_id == Order.id, Payment.metodo == "TRANSFER", Payment.estado != "CONFIRMED")
    )
    return (
        select(Order, accepted.c.aceptado_en)
        .join(accepted, accepted.c.order_id == Order.id)
        .where(~unconfirmed_transfer)
        .options(
            selectinload(Order.items).selectinload(OrderItem.modifiers).selectinload(OrderItemModifier.modifier)
        )
    )


def list_queue(db: Session) -> list[tuple[Order, datetime]]:
    stmt = _ticket_query().where(Order.estado.in_(QUEUE_STATES)).order_by(Order.id.asc())
    rows = [(order, aceptado_en) for order, aceptado_en in db.execute(stmt).all()]
    # FIFO estable por aceptación; el id solo desempata instantes idénticos.
    return sorted(rows, key=lambda row: row[1])


def get_ticket(db: Session, order_id: uuid.UUID) -> tuple[Order, datetime] | None:
    row = db.execute(_ticket_query().where(Order.id == order_id)).first()
    return (row[0], row[1]) if row else None
