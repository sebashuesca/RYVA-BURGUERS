"""Tarea 3 (Día 5): transiciones del KDS ACCEPTED -> PREPARING -> READY -> DELIVERED."""

import json
import logging
import time
import uuid

import pytest
import redis
from sqlalchemy import select

from _common.messaging import kitchen_publisher
from _common.models import Order, OrderStatusHistory
from tests.support.factories import create_user_and_login, create_web_order
from tests.support.kitchen_helpers import create_pos_order, force_order_state, kitchen_action


@pytest.fixture()
def staff(db_session, apps, seeded):
    users = {role: create_user_and_login(db_session, apps["identity"], role) for role in ("ADMIN", "CASHIER", "KITCHEN")}
    return {role: token for role, (_, token) in users.items()} | {f"{r}_id": u.id for r, (u, _) in users.items()}


def _kitchen_states(pubsub, order_id: str, expected: int, timeout: float = 2.0) -> list[str]:
    states, deadline = [], time.monotonic() + timeout
    while time.monotonic() < deadline and len(states) < expected:
        msg = pubsub.get_message(timeout=0.1)
        if msg and msg.get("type") == "message":
            data = json.loads(msg["data"])
            if data["order_id"] == order_id:
                states.append(data["estado"])
    return states


def test_full_kitchen_flow_step_by_step(new_session, apps, seeded, staff, kitchen_pubsub):
    product, termino = seeded
    order = create_pos_order(apps["orders"], staff["CASHIER"], product, termino, "CASH")
    kitchen = apps["kitchen"]

    for action, token, expected in [
        ("start", staff["KITCHEN"], "PREPARING"),
        ("ready", staff["KITCHEN"], "READY"),
        ("deliver", staff["CASHIER"], "DELIVERED"),
    ]:
        resp = kitchen_action(kitchen, token, order["id"], action)
        assert resp.status_code == 200, resp.text
        assert resp.json()["estado"] == expected

    assert _kitchen_states(kitchen_pubsub, order["id"], expected=4) == ["ACCEPTED", "PREPARING", "READY", "DELIVERED"]
    with new_session() as session:
        history = session.scalars(
            select(OrderStatusHistory)
            .where(OrderStatusHistory.order_id == uuid.UUID(order["id"]))
            .order_by(OrderStatusHistory.fecha.asc())
        ).all()
    assert [(h.estado_anterior, h.estado_nuevo) for h in history] == [
        (None, "ACCEPTED"),
        ("ACCEPTED", "PREPARING"),
        ("PREPARING", "READY"),
        ("READY", "DELIVERED"),
    ]
    assert [h.actor_id for h in history[1:]] == [staff["KITCHEN_id"], staff["KITCHEN_id"], staff["CASHIER_id"]]
    assert kitchen.get("/tickets", headers={"Authorization": f"Bearer {staff['KITCHEN']}"}).json() == []


def test_invalid_transitions_are_rejected_without_changes(new_session, apps, seeded, staff):
    product, termino = seeded
    kitchen, cook = apps["kitchen"], staff["KITCHEN"]
    accepted = create_pos_order(apps["orders"], staff["CASHIER"], product, termino, "CASH")

    for action in ("ready", "deliver"):
        resp = kitchen_action(kitchen, cook, accepted["id"], action)
        assert resp.status_code == 409 and resp.json()["code"] == "invalid_transition"

    assert kitchen_action(kitchen, cook, accepted["id"], "start").status_code == 200
    assert kitchen_action(kitchen, cook, accepted["id"], "deliver").status_code == 409
    assert kitchen_action(kitchen, cook, accepted["id"], "start").status_code == 409

    delivered = create_pos_order(apps["orders"], staff["CASHIER"], product, termino, "CASH")
    force_order_state(new_session, delivered["id"], "DELIVERED")
    for action in ("start", "ready", "deliver"):
        assert kitchen_action(kitchen, cook, delivered["id"], action).status_code == 409

    with new_session() as session:
        assert session.get(Order, uuid.UUID(accepted["id"])).estado == "PREPARING"


@pytest.mark.parametrize("payment_method", ["CASH", "TRANSFER"])
def test_kitchen_cannot_pull_pending_web_orders(new_session, apps, seeded, staff, payment_method):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, payment_method)

    resp = kitchen_action(apps["kitchen"], staff["KITCHEN"], order["id"], "start")

    assert resp.status_code == 409 and resp.json()["code"] == "invalid_transition"
    with new_session() as session:
        assert session.get(Order, uuid.UUID(order["id"])).estado == "PENDING"


def test_unconfirmed_transfer_forced_to_accepted_cannot_be_cooked(new_session, apps, seeded, staff):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "TRANSFER")
    force_order_state(new_session, order["id"], "ACCEPTED")

    resp = kitchen_action(apps["kitchen"], staff["KITCHEN"], order["id"], "start")

    assert resp.status_code == 403 and resp.json()["code"] == "transfer_requires_admin"


def test_role_rules_and_unknown_orders(apps, seeded, staff):
    product, termino = seeded
    kitchen = apps["kitchen"]
    order = create_pos_order(apps["orders"], staff["CASHIER"], product, termino, "CASH")

    assert kitchen_action(kitchen, None, order["id"], "start").status_code == 401
    assert kitchen_action(kitchen, staff["CASHIER"], order["id"], "start").status_code == 403
    assert kitchen_action(kitchen, staff["ADMIN"], order["id"], "start").status_code == 200
    assert kitchen_action(kitchen, staff["CASHIER"], order["id"], "ready").status_code == 403
    assert kitchen_action(kitchen, staff["KITCHEN"], order["id"], "ready").status_code == 200
    assert kitchen_action(kitchen, staff["CASHIER"], order["id"], "deliver").status_code == 200

    assert kitchen_action(kitchen, staff["KITCHEN"], str(uuid.uuid4()), "start").status_code == 404
    assert kitchen_action(kitchen, staff["KITCHEN"], order["id"], "cancel").status_code == 404


def test_transition_survives_redis_outage(new_session, apps, seeded, staff, monkeypatch, caplog):
    product, termino = seeded
    order = create_pos_order(apps["orders"], staff["CASHIER"], product, termino, "CASH")

    def _redis_down():
        raise redis.ConnectionError("redis caído (simulado)")

    monkeypatch.setattr(kitchen_publisher, "get_redis_client", _redis_down)
    with caplog.at_level(logging.WARNING, logger="ryva.kitchen_publisher"):
        resp = kitchen_action(apps["kitchen"], staff["KITCHEN"], order["id"], "start")

    assert resp.status_code == 200 and resp.json()["estado"] == "PREPARING"
    with new_session() as session:
        assert session.get(Order, uuid.UUID(order["id"])).estado == "PREPARING"
    assert any("cocina" in rec.getMessage() for rec in caplog.records)
