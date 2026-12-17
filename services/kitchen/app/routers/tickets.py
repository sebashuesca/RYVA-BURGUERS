"""Rutas del KDS: cola de tickets y avance de estados (RBAC por acción)."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from _common.db import get_db
from _common.models import User

from ..dependencies.auth import require_cook, require_deliverer, require_queue_viewer
from ..schemas.tickets import KitchenTicketOut
from ..services import kitchen_service as svc

router = APIRouter(tags=["kds"])


@router.get("/tickets", response_model=list[KitchenTicketOut])
def list_tickets(db: Session = Depends(get_db), _user: User = Depends(require_queue_viewer)) -> list[KitchenTicketOut]:
    return svc.list_tickets(db)


@router.post("/tickets/{order_id}/start", response_model=KitchenTicketOut)
def start_ticket(order_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_cook)) -> KitchenTicketOut:
    return svc.perform_action(db, order_id, "start", actor_user_id=user.id)


@router.post("/tickets/{order_id}/ready", response_model=KitchenTicketOut)
def ready_ticket(order_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_cook)) -> KitchenTicketOut:
    return svc.perform_action(db, order_id, "ready", actor_user_id=user.id)


@router.post("/tickets/{order_id}/deliver", response_model=KitchenTicketOut)
def deliver_ticket(
    order_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(require_deliverer)
) -> KitchenTicketOut:
    return svc.perform_action(db, order_id, "deliver", actor_user_id=user.id)
