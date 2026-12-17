"""Flujo A (web pública): los pedidos quedan PENDING y esperan aprobación (Telegram / Admin API)."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from _common.auth import get_optional_user
from _common.db import get_db
from _common.domain.errors import NotFoundError
from _common.models import User
from _common.use_cases.create_order import create_order as create_order_uc
from _common.repositories.order_repository import load_order_by_idempotency, load_order_full
from _common.schemas import OrderCreateIn, OrderOut, PaymentOut
from _common.use_cases.order_transitions import declare_transfer_payment

router = APIRouter(tags=["orders: public"])

STAFF_ROLES = ("ADMIN", "CASHIER")


def _ensure_pos_origin_is_staff(payload: OrderCreateIn, user: User | None) -> None:
    if payload.origen != "POS":
        return
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Autenticación requerida para pedidos POS")
    if (user.role.nombre if user.role else None) not in STAFF_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Rol insuficiente para registrar pedidos POS")


@router.post("/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreateIn,
    response: Response,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> OrderOut:
    """Crea el pedido en PENDING y encola ORDER_CREATED en el outbox. Nunca va directo a cocina."""
    _ensure_pos_origin_is_staff(payload, user)
    order, created = create_order_uc(db, payload, actor_user_id=user.id if user else None)
    if not created:
        response.status_code = status.HTTP_200_OK
    return OrderOut.model_validate(order)


@router.post("/orders/{order_id}/payment/declare", response_model=PaymentOut)
def declare_transfer(order_id: uuid.UUID, db: Session = Depends(get_db)) -> PaymentOut:
    """El cliente declara la transferencia: Payment -> DECLARED; el pedido sigue PENDING (P0)."""
    return PaymentOut.model_validate(declare_transfer_payment(db, order_id))


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: uuid.UUID, db: Session = Depends(get_db)) -> OrderOut:
    order = load_order_full(db, order_id)
    if order is None:
        raise NotFoundError("Pedido no encontrado")
    return OrderOut.model_validate(order)


@router.get("/orders/by-idempotency/{idempotency_key}", response_model=OrderOut)
def get_order_by_idempotency(idempotency_key: str, db: Session = Depends(get_db)) -> OrderOut:
    order = load_order_by_idempotency(db, idempotency_key)
    if order is None:
        raise NotFoundError("Pedido no encontrado")
    return OrderOut.model_validate(order)
