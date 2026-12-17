"""Helpers para escenarios de cocina (KDS)."""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import sessionmaker

from _common.models import Order
from _common.use_cases.order_transitions import accept_order
from tests.support.factories import auth_header, order_payload


def create_pos_order(orders: TestClient, token: str, product, termino, payment_method: str = "CASH") -> dict:
    resp = orders.post(
        "/pos",
        json=order_payload(product, termino, origen="POS", payment_method=payment_method),
        headers=auth_header(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def accept_web_order(new_session: sessionmaker, order_id: str) -> None:
    with new_session() as session:
        accept_order(session, uuid.UUID(order_id), actor_user_id=None, actor_role="ADMIN")


def force_order_state(new_session: sessionmaker, order_id: str, estado: str) -> None:
    """Fuerza un estado en BD (simula datos inconsistentes o históricos)."""
    with new_session() as session:
        session.execute(update(Order).where(Order.id == uuid.UUID(order_id)).values(estado=estado))
        session.commit()


def kitchen_action(kitchen: TestClient, token: str | None, order_id: str, action: str):
    headers = auth_header(token) if token else {}
    return kitchen.post(f"/tickets/{order_id}/{action}", headers=headers)
