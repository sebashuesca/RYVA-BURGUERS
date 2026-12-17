"""Flujo B (/posprivate) y acciones de personal autenticado (ADMIN / CASHIER)."""

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from _common.auth import require_roles
from _common.db import get_db
from _common.models import User
from _common.use_cases.create_order import create_order as create_order_uc
from _common.schemas import OrderCreateIn, OrderOut
from _common.use_cases.order_transitions import accept_order

router = APIRouter(tags=["orders: staff"])

require_staff = require_roles("ADMIN", "CASHIER")


@router.post("/pos", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
@router.post("/orders/pos", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_pos_order(
    payload: OrderCreateIn,
    response: Response,
    db: Session = Depends(get_db),
    staff_user: User = Depends(require_staff),
) -> OrderOut:
    """Pedido del portal privado: CASH/LOCAL_CARD directo a cocina; TRANSFER espera al ADMIN."""
    pos_payload = payload.model_copy(update={"origen": "POS"})
    # El personal ve el pedido completo por rol; el token de seguimiento no aplica aquí.
    order, created, _tracking_token = create_order_uc(db, pos_payload, actor_user_id=staff_user.id, direct_pos=True)
    if not created:
        response.status_code = status.HTTP_200_OK
    return OrderOut.model_validate(order)


@router.post("/orders/{order_id}/accept", response_model=OrderOut)
def accept_pending_order(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    staff_user: User = Depends(require_staff),
) -> OrderOut:
    """Acepta un pedido web (solo ADMIN, si no 403); TRANSFER sin confirmar -> 403 (Regla P0)."""
    role_name = staff_user.role.nombre if staff_user.role else None
    return OrderOut.model_validate(
        accept_order(db, order_id, actor_user_id=staff_user.id, actor_role=role_name)
    )
