"""Decisión aprobada (Día 5): /posprivate con TRANSFER queda PENDING hasta la confirmación del ADMIN."""

import uuid

import pytest
from sqlalchemy import select

from _common.models import OutboxEvent
from tests.support.factories import auth_header, create_user_and_login
from tests.support.kitchen_helpers import create_pos_order
from tests.support.redis_helpers import count_kitchen_messages, wait_for_kitchen_order


@pytest.mark.parametrize("payment_method", ["CASH", "LOCAL_CARD"])
def test_pos_cash_and_card_still_enter_kitchen_directly(db_session, apps, seeded, kitchen_pubsub, payment_method):
    product, termino = seeded
    _, cashier = create_user_and_login(db_session, apps["identity"], "CASHIER")

    order = create_pos_order(apps["orders"], cashier, product, termino, payment_method)

    assert (order["estado"], order["payments"][0]["estado"]) == ("ACCEPTED", "CONFIRMED")
    assert wait_for_kitchen_order(kitchen_pubsub, order["id"]) is not None


def test_pos_transfer_waits_for_admin_confirmation(db_session, new_session, apps, seeded, kitchen_pubsub):
    product, termino = seeded
    _, cashier = create_user_and_login(db_session, apps["identity"], "CASHIER")
    _, admin = create_user_and_login(db_session, apps["identity"], "ADMIN")

    order = create_pos_order(apps["orders"], cashier, product, termino, "TRANSFER")

    assert order["origen"] == "POS"
    assert (order["estado"], order["payments"][0]["estado"]) == ("PENDING", "PENDING")
    assert count_kitchen_messages(kitchen_pubsub, order["id"]) == 0
    with new_session() as session:
        (event,) = session.scalars(select(OutboxEvent).where(OutboxEvent.order_id == uuid.UUID(order["id"]))).all()
    assert (event.payload["origen"], event.payload["payment_method"]) == ("POS", "TRANSFER")

    cashier_accept = apps["orders"].post(f"/orders/{order['id']}/accept", headers=auth_header(cashier))
    assert cashier_accept.status_code == 403 and cashier_accept.json()["code"] == "transfer_requires_admin"

    confirm = apps["admin"].post(f"/payments/{order['payments'][0]['id']}/confirm", headers=auth_header(admin))
    assert confirm.status_code == 200
    event = wait_for_kitchen_order(kitchen_pubsub, order["id"])
    assert event is not None and event["estado"] == "ACCEPTED"
