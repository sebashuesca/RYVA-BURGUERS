"""Agregaciones para reportes operativos."""

from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from _common.models import Order, Payment


def count_orders_by_status(db: Session) -> dict[str, int]:
    rows = db.execute(select(Order.estado, func.count(Order.id)).group_by(Order.estado)).all()
    return {str(k): int(v) for k, v in rows}


def count_orders_by_origin(db: Session) -> dict[str, int]:
    rows = db.execute(select(Order.origen, func.count(Order.id)).group_by(Order.origen)).all()
    return {str(k): int(v) for k, v in rows}


def confirmed_totals_by_method(db: Session) -> list[tuple[str, Decimal, int]]:
    rows = db.execute(
        select(Payment.metodo, func.coalesce(func.sum(Payment.monto), 0), func.count(Payment.id))
        .where(Payment.estado == "CONFIRMED")
        .group_by(Payment.metodo)
    ).all()
    return [(str(metodo), Decimal(str(total)), int(count)) for metodo, total, count in rows]
