"""
Flujo A (web pública): los pedidos quedan PENDING y esperan aprobación (Telegram / Admin API).

Lecturas públicas solo con el token de seguimiento (`X-Order-Token`), siendo el dueño
autenticado o siendo personal; en cualquier otro caso, 404 indistinguible de un pedido inexistente.
"""

import uuid

from fastapi import APIRouter, Depends, Header, Response, status
from sqlalchemy.orm import Session

from _common.auth import get_optional_user, require_roles
from _common.db import get_db
from _common.domain.order_access import ensure_pos_origin_is_staff
from _common.models import User
from _common.schemas import OrderCreateIn, OrderOut
from _common.use_cases import order_queries
from _common.use_cases.create_order import create_order as create_order_uc

from ..schemas.orders import OrderCreatedOut, PublicOrderOut, PublicPaymentOut
from ..services import order_access_service

router = APIRouter(tags=["orders: public"])

require_staff = require_roles("ADMIN", "CASHIER")


def _role_of(user: User | None) -> str | None:
    if user is None:
        return None
    return user.role.nombre if user.role else None


def presented_order_token(x_order_token: str | None = Header(default=None, alias="X-Order-Token")) -> str | None:
    return order_access_service.normalize_presented_token(x_order_token)


@router.post("/orders", response_model=OrderCreatedOut, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: OrderCreateIn,
    response: Response,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
) -> OrderCreatedOut:
    """Crea el pedido en PENDING y encola ORDER_CREATED. El token de seguimiento solo viaja en el 201."""
    ensure_pos_origin_is_staff(payload.origen, _role_of(user))
    order, created, tracking_token = create_order_uc(db, payload, actor_user_id=user.id if user else None)
    if not created:
        response.status_code = status.HTTP_200_OK
    return OrderCreatedOut.model_validate(order).model_copy(update={"tracking_token": tracking_token})


@router.post("/orders/{order_id}/payment/declare", response_model=PublicPaymentOut)
def declare_transfer(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
    token: str | None = Depends(presented_order_token),
) -> PublicPaymentOut:
    """El cliente declara la transferencia: Payment -> DECLARED; el pedido sigue PENDING (P0)."""
    payment = order_access_service.declare_transfer(db, order_id, viewer=user, presented_token=token)
    return PublicPaymentOut.model_validate(payment)


@router.get("/orders/by-idempotency/{idempotency_key}", response_model=OrderOut)
def get_order_by_idempotency(
    idempotency_key: str,
    db: Session = Depends(get_db),
    _staff: User = Depends(require_staff),
) -> OrderOut:
    """Solo personal: la clave de idempotencia no es un secreto de lectura."""
    return OrderOut.model_validate(order_queries.get_order_by_idempotency(db, idempotency_key))


@router.get("/orders/{order_id}", response_model=PublicOrderOut)
def get_order(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
    token: str | None = Depends(presented_order_token),
) -> PublicOrderOut:
    order = order_access_service.get_visible_order(db, order_id, viewer=user, presented_token=token)
    return PublicOrderOut.model_validate(order)
