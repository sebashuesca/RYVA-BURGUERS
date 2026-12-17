"""Tarea 3: Flujo B (/posprivate) directo a cocina y endpoints de personal del servicio orders."""

import uuid

from sqlalchemy import select

from _common.models import OrderStatusHistory, OutboxEvent
from tests.support.factories import (
    auth_header,
    create_user_and_login,
    create_web_order,
    order_payload,
    order_token_header,
)
from tests.support.redis_helpers import count_kitchen_messages, wait_for_kitchen_order


def test_pos_requires_staff_role(db_session, apps, seeded):
    product, termino = seeded
    _, kitchen_token = create_user_and_login(db_session, apps["identity"], "KITCHEN")
    payload = order_payload(product, termino, origen="POS")

    assert apps["orders"].post("/pos", json=payload).status_code == 401
    assert apps["orders"].post("/pos", json=payload, headers=auth_header(kitchen_token)).status_code == 403


def test_pos_order_goes_directly_to_accepted_and_kitchen(db_session, new_session, apps, seeded, kitchen_pubsub):
    product, termino = seeded
    cashier, cashier_token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    payload = order_payload(product, termino, origen="POS", cantidad=2)
    payload["precio"] = "0.01"  # El cliente no puede imponer precios: se recalculan en servidor.

    resp = apps["orders"].post("/pos", json=payload, headers=auth_header(cashier_token))

    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["origen"] == "POS"
    assert body["estado"] == "ACCEPTED"
    assert body["user_id"] == str(cashier.id)
    assert body["total"] == "250.00"
    assert body["payments"][0]["estado"] == "CONFIRMED"

    event = wait_for_kitchen_order(kitchen_pubsub, body["id"])
    assert event is not None and event["origen"] == "POS" and event["estado"] == "ACCEPTED"

    order_id = uuid.UUID(body["id"])
    with new_session() as session:
        assert session.scalars(select(OutboxEvent).where(OutboxEvent.order_id == order_id)).all() == []
        history = session.scalars(
            select(OrderStatusHistory).where(OrderStatusHistory.order_id == order_id)
        ).all()
    assert [(h.estado_nuevo, h.actor_id) for h in history] == [("ACCEPTED", cashier.id)]


def test_pos_idempotent_replay_returns_200_without_second_kitchen_publish(db_session, apps, seeded, kitchen_pubsub):
    product, termino = seeded
    _, cashier_token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    payload = order_payload(product, termino, origen="POS")

    first = apps["orders"].post("/pos", json=payload, headers=auth_header(cashier_token))
    second = apps["orders"].post("/pos", json=payload, headers=auth_header(cashier_token))

    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == second.json()["id"]
    assert count_kitchen_messages(kitchen_pubsub, first.json()["id"], window=0.8) == 1


def test_public_endpoint_never_sends_web_orders_to_kitchen_even_if_origen_pos_is_sent(
    db_session, apps, seeded, kitchen_pubsub
):
    product, termino = seeded
    _, cashier_token = create_user_and_login(db_session, apps["identity"], "CASHIER")

    anon = apps["orders"].post("/orders", json=order_payload(product, termino, origen="POS"))
    assert anon.status_code == 401

    resp = apps["orders"].post(
        "/orders", json=order_payload(product, termino, origen="POS"), headers=auth_header(cashier_token)
    )
    assert resp.status_code == 201
    assert resp.json()["estado"] == "PENDING"
    assert count_kitchen_messages(kitchen_pubsub, resp.json()["id"]) == 0


def test_staff_accept_endpoint_enforces_p0_and_accepts_cash(db_session, apps, seeded, kitchen_pubsub):
    product, termino = seeded
    _, cashier_token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    transfer = create_web_order(apps["orders"], product, termino, "TRANSFER")
    cash = create_web_order(apps["orders"], product, termino, "CASH")

    declared = apps["orders"].post(f"/orders/{transfer['id']}/payment/declare", headers=order_token_header(transfer))
    assert declared.json()["estado"] == "DECLARED"

    blocked = apps["orders"].post(f"/orders/{transfer['id']}/accept", headers=auth_header(cashier_token))
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "transfer_requires_admin"

    ok = apps["orders"].post(f"/orders/{cash['id']}/accept", headers=auth_header(cashier_token))
    assert ok.status_code == 200 and ok.json()["estado"] == "ACCEPTED"
    assert wait_for_kitchen_order(kitchen_pubsub, cash["id"]) is not None

    again = apps["orders"].post(f"/orders/{cash['id']}/accept", headers=auth_header(cashier_token))
    assert again.status_code == 409


def test_accept_requires_staff_and_unknown_order_is_404(db_session, apps):
    _, cashier_token = create_user_and_login_seeded(db_session, apps)
    missing = uuid.uuid4()
    assert apps["orders"].post(f"/orders/{missing}/accept").status_code == 401
    assert apps["orders"].post(f"/orders/{missing}/accept", headers=auth_header(cashier_token)).status_code == 404
    assert apps["orders"].post(f"/orders/{missing}/payment/declare").status_code == 404


def create_user_and_login_seeded(db_session, apps):
    from backend.scripts.seed_demo import seed_demo_data

    seed_demo_data(db_session)
    return create_user_and_login(db_session, apps["identity"], "CASHIER")
