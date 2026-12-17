"""
Decisiones de pago de un ADMIN (Admin API). Es el ÚNICO camino que habilita un TRANSFER (Regla P0):
la confirmación bancaria explícita lleva el pedido PENDING -> ACCEPTED y lo envía a cocina.
"""

import uuid

from sqlalchemy.orm import Session

from ..domain.errors import PaymentStateConflict
from ..domain.order_states import validate_order_transition
from ..messaging.kitchen_publisher import safe_publish_kitchen_order
from ..models import OrderStatusHistory, Payment, utcnow
from ..repositories.order_repository import get_order_for_update, get_payment_for_update, load_order_full

DECIDABLE_PAYMENT_STATES = ("PENDING", "DECLARED")


def _lock_decidable_payment(db: Session, payment_id: uuid.UUID, verb: str) -> Payment:
    payment = get_payment_for_update(db, payment_id)
    if payment.estado not in DECIDABLE_PAYMENT_STATES:
        db.rollback()
        raise PaymentStateConflict(f"El pago en estado '{payment.estado}' no puede {verb}")
    return payment


def confirm_payment(
    db: Session,
    payment_id: uuid.UUID,
    *,
    admin_user_id: uuid.UUID,
    target_status: str = "ACCEPTED",
) -> Payment:
    payment = _lock_decidable_payment(db, payment_id, "confirmarse")
    order = get_order_for_update(db, payment.order_id)

    previous = order.estado
    moves_order = previous in ("PENDING", "ACCEPTED") and previous != target_status
    if moves_order:
        try:
            validate_order_transition(previous, target_status)
        except Exception:
            db.rollback()
            raise

    now = utcnow()
    payment.estado = "CONFIRMED"
    payment.confirmado_por = admin_user_id
    payment.confirmado_en = now
    if moves_order:
        order.estado = target_status
        db.add(
            OrderStatusHistory(
                order_id=order.id,
                estado_anterior=previous,
                estado_nuevo=target_status,
                actor_id=admin_user_id,
                fecha=now,
            )
        )
    db.commit()

    # Solo se publica si ESTA llamada llevó el pedido a cocina; si ya estaba ACCEPTED, no se duplica.
    if moves_order and previous == "PENDING" and target_status == "ACCEPTED":
        loaded = load_order_full(db, order.id)
        if loaded is not None:
            safe_publish_kitchen_order(loaded)
    db.refresh(payment)
    return payment


def reject_payment(db: Session, payment_id: uuid.UUID, *, admin_user_id: uuid.UUID) -> Payment:
    payment = _lock_decidable_payment(db, payment_id, "rechazarse")
    order = get_order_for_update(db, payment.order_id)

    previous = order.estado
    rejects_order = previous in ("PENDING", "ACCEPTED")
    if rejects_order:
        try:
            # ACCEPTED -> REJECTED no está permitido: el pedido ya está en cocina (409).
            validate_order_transition(previous, "REJECTED")
        except Exception:
            db.rollback()
            raise

    now = utcnow()
    payment.estado = "REJECTED"
    payment.confirmado_por = admin_user_id
    payment.confirmado_en = now
    if rejects_order:
        order.estado = "REJECTED"
        db.add(
            OrderStatusHistory(
                order_id=order.id,
                estado_anterior=previous,
                estado_nuevo="REJECTED",
                actor_id=admin_user_id,
                fecha=now,
            )
        )
    db.commit()
    db.refresh(payment)
    return payment
