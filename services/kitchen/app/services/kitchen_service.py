"""Casos de uso del KDS: cola y avance de estados reutilizando el dominio compartido."""

from datetime import datetime
import uuid

from sqlalchemy.orm import Session

from _common.domain.errors import NotFoundError
from _common.models import Order
from _common.use_cases.order_transitions import advance_order

from ..repositories import kitchen_repository as repo
from ..schemas.tickets import KitchenItemOut, KitchenTicketOut

KITCHEN_ACTIONS = {"start": "PREPARING", "ready": "READY", "deliver": "DELIVERED"}


def to_ticket(order: Order, aceptado_en: datetime | None) -> KitchenTicketOut:
    return KitchenTicketOut(
        order_id=order.id,
        origen=order.origen,
        estado=order.estado,
        total=order.total,
        tiempo_estimado=order.tiempo_estimado,
        aceptado_en=aceptado_en,
        items=[
            KitchenItemOut(
                nombre=item.nombre_snapshot,
                cantidad=item.cantidad,
                notas=item.notas,
                modificadores=[m.modifier.nombre for m in item.modifiers],
            )
            for item in order.items
        ],
    )


def list_tickets(db: Session) -> list[KitchenTicketOut]:
    return [to_ticket(order, aceptado_en) for order, aceptado_en in repo.list_queue(db)]


def perform_action(db: Session, order_id: uuid.UUID, action: str, *, actor_user_id: uuid.UUID) -> KitchenTicketOut:
    target = KITCHEN_ACTIONS.get(action)
    if target is None:
        raise NotFoundError("Acción de cocina no encontrada")
    # advance_order valida la máquina de estados (PENDING nunca pasa a cocina) y la Regla P0.
    order = advance_order(db, order_id, target, actor_user_id=actor_user_id)
    row = repo.get_ticket(db, order_id)
    return to_ticket(*row) if row else to_ticket(order, None)
