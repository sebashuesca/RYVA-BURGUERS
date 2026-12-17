"""Bandeja administrativa de pedidos (lectura con filtros)."""

from sqlalchemy.orm import Session

from _common.models import Order

from ..repositories import order_repository as repo


def list_orders(db: Session, *, estado: str | None, origen: str | None) -> list[Order]:
    return repo.list_orders(db, estado=estado, origen=origen)
