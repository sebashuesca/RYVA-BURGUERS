"""Bandeja operativa: listado de pedidos y decisiones de pago (único camino P0 para TRANSFER)."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from _common.db import get_db
from _common.models import User
from _common.use_cases.payment_decisions import confirm_payment as confirm_payment_uc
from _common.use_cases.payment_decisions import reject_payment as reject_payment_uc

from ..dependencies.auth import require_admin
from ..schemas.payments import OrderOut, PaymentDecisionIn, PaymentOut
from ..services import order_inbox_service

router = APIRouter(tags=["admin: pedidos y pagos"], dependencies=[Depends(require_admin)])


@router.get("/orders", response_model=list[OrderOut])
def list_orders(
    estado: str | None = Query(default=None),
    origen: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[OrderOut]:
    return [OrderOut.model_validate(o) for o in order_inbox_service.list_orders(db, estado=estado, origen=origen)]


@router.post("/payments/{payment_id}/confirm", response_model=PaymentOut)
def confirm_payment(
    payment_id: uuid.UUID,
    payload: PaymentDecisionIn | None = None,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
) -> PaymentOut:
    """Confirmación bancaria explícita: único camino que habilita un TRANSFER (Regla P0)."""
    target_status = payload.target_order_status if payload and payload.target_order_status else "ACCEPTED"
    payment = confirm_payment_uc(db, payment_id, admin_user_id=admin_user.id, target_status=target_status)
    return PaymentOut.model_validate(payment)


@router.post("/payments/{payment_id}/reject", response_model=PaymentOut)
def reject_payment(
    payment_id: uuid.UUID,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_admin),
) -> PaymentOut:
    return PaymentOut.model_validate(reject_payment_uc(db, payment_id, admin_user_id=admin_user.id))
