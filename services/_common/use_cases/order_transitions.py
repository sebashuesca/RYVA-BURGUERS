"""Transiciones de pedidos: declarar transferencia, aceptar, rechazar y avanzar en cocina."""

import uuid

from sqlalchemy.orm import Session

from ..domain.errors import InvalidCommandError, PaymentStateConflict
from ..domain.order_entry import ensure_web_accept_by_admin
from ..domain.order_states import validate_order_transition
from ..domain.transfer_guard import ensure_transfer_p0_guard
from ..messaging.kitchen_publisher import safe_publish_kitchen_order
from ..models import Order, OrderStatusHistory, Payment, utcnow
from ..repositories.order_repository import get_order_for_update, load_order_full


def _record_transition(db: Session, order: Order, target: str, actor_user_id: uuid.UUID | None) -> None:
    validate_order_transition(order.estado, target)
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            estado_anterior=order.estado,
            estado_nuevo=target,
            actor_id=actor_user_id,
            fecha=utcnow(),
        )
    )
    order.estado = target


def _reload(db: Session, order_id: uuid.UUID) -> Order:
    loaded = load_order_full(db, order_id)
    assert loaded is not None
    return loaded


def declare_transfer_payment(db: Session, order_id: uuid.UUID) -> Payment:
    """El cliente declara haber transferido: Payment -> DECLARED; el pedido sigue PENDING (P0)."""
    order = get_order_for_update(db, order_id)
    payment = next((p for p in order.payments if p.metodo == "TRANSFER"), None)
    if payment is None:
        db.rollback()
        raise InvalidCommandError("El pedido no tiene un pago con método TRANSFER")
    if payment.estado == "DECLARED":
        db.commit()  # Idempotente: libera el candado sin expirar el objeto (expire_on_commit=False).
        return payment
    if payment.estado != "PENDING":
        db.rollback()
        raise PaymentStateConflict(f"El pago en estado '{payment.estado}' no puede declararse")

    payment.estado = "DECLARED"
    db.commit()
    db.refresh(payment)
    return payment


def accept_order(
    db: Session, order_id: uuid.UUID, *, actor_user_id: uuid.UUID | None, actor_role: str | None
) -> Order:
    """
    PENDING -> ACCEPTED (Telegram o personal). Bloqueado por P0 si hay TRANSFER sin confirmar
    y, para pedidos web públicos, si el actor no es ADMIN.
    """
    order = get_order_for_update(db, order_id)
    try:
        ensure_transfer_p0_guard(order.payments)
        ensure_web_accept_by_admin(order.origen, actor_role)
        _record_transition(db, order, "ACCEPTED", actor_user_id)
    except Exception:
        db.rollback()
        raise
    db.commit()

    loaded = _reload(db, order_id)
    safe_publish_kitchen_order(loaded)
    return loaded


KITCHEN_TARGETS = frozenset({"PREPARING", "READY", "DELIVERED"})


def advance_order(db: Session, order_id: uuid.UUID, target: str, *, actor_user_id: uuid.UUID | None) -> Order:
    """
    Avance de cocina ACCEPTED -> PREPARING -> READY -> DELIVERED.
    Valida la máquina de estados y, además, la Regla P0: un TRANSFER sin confirmar
    nunca se cocina aunque el pedido haya quedado ACCEPTED por un dato inconsistente.
    """
    if target not in KITCHEN_TARGETS:
        raise InvalidCommandError(f"Estado de cocina desconocido: {target}")
    order = get_order_for_update(db, order_id)
    try:
        validate_order_transition(order.estado, target)
        ensure_transfer_p0_guard(order.payments)
        _record_transition(db, order, target, actor_user_id)
    except Exception:
        db.rollback()
        raise
    db.commit()

    loaded = _reload(db, order_id)
    safe_publish_kitchen_order(loaded)
    return loaded


def reject_order(db: Session, order_id: uuid.UUID, *, actor_user_id: uuid.UUID | None) -> Order:
    """PENDING -> REJECTED; los pagos PENDING/DECLARED quedan REJECTED."""
    order = get_order_for_update(db, order_id)
    try:
        _record_transition(db, order, "REJECTED", actor_user_id)
    except Exception:
        db.rollback()
        raise
    now = utcnow()
    for payment in order.payments:
        if payment.estado in ("PENDING", "DECLARED"):
            payment.estado = "REJECTED"
            payment.confirmado_por = actor_user_id
            payment.confirmado_en = now
    db.commit()
    return _reload(db, order_id)
