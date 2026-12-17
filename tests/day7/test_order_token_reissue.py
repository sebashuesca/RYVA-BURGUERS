"""Día 7, M1: un reintento idempotente de `POST /orders` reemite el token de seguimiento."""

import hashlib
import uuid

from sqlalchemy import func, select

from _common.models import Order, OutboxEvent
from tests.support.factories import auth_header, create_user_and_login, order_payload
from tests.support.redis_helpers import count_kitchen_messages

INTERNAL_FIELDS = ("user_id", "idempotency_key", "status_history")


def _get(apps, order_id: str, token: str):
    return apps["orders"].get(f"/orders/{order_id}", headers={"X-Order-Token": token})


def test_idempotent_replay_reissues_usable_token(apps, seeded, new_session):
    product, termino = seeded
    payload = order_payload(product, termino, payment_method="TRANSFER")

    first = apps["orders"].post("/orders", json=payload)
    replay = apps["orders"].post("/orders", json=payload)

    assert (first.status_code, replay.status_code) == (201, 200)
    old_token, new_token = first.json()["tracking_token"], replay.json()["tracking_token"]
    assert replay.json()["id"] == first.json()["id"]
    assert isinstance(new_token, str) and len(new_token) >= 32 and new_token != old_token

    assert _get(apps, first.json()["id"], old_token).status_code == 404
    fetched = _get(apps, first.json()["id"], new_token)
    assert fetched.status_code == 200
    body = fetched.json()
    for field in INTERNAL_FIELDS:
        assert field not in body
    assert all("confirmado_por" not in payment for payment in body["payments"])

    with new_session() as session:
        order_id = uuid.UUID(first.json()["id"])
        assert session.scalar(select(func.count(Order.id))) == 1
        assert session.scalar(select(func.count(OutboxEvent.id)).where(OutboxEvent.order_id == order_id)) == 1
        stored = session.get(Order, order_id).tracking_token_hash
    assert stored == hashlib.sha256(new_token.encode()).hexdigest()
    assert new_token not in stored


def test_replayed_transfer_stays_pending_and_off_kitchen(apps, seeded, kitchen_pubsub):
    product, termino = seeded
    payload = order_payload(product, termino, payment_method="TRANSFER")

    first = apps["orders"].post("/orders", json=payload)
    replay = apps["orders"].post("/orders", json=payload)

    assert replay.status_code == 200 and replay.json()["estado"] == "PENDING"
    assert count_kitchen_messages(kitchen_pubsub, first.json()["id"]) == 0


def test_replayed_pos_cash_order_reaches_kitchen_once(db_session, apps, seeded, kitchen_pubsub):
    product, termino = seeded
    _, cashier_token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    payload = order_payload(product, termino, origen="POS", payment_method="CASH")

    first = apps["orders"].post("/pos", json=payload, headers=auth_header(cashier_token))
    replay = apps["orders"].post("/pos", json=payload, headers=auth_header(cashier_token))

    assert (first.status_code, replay.status_code) == (201, 200)
    assert replay.json()["estado"] == "ACCEPTED"
    assert count_kitchen_messages(kitchen_pubsub, first.json()["id"]) == 1
