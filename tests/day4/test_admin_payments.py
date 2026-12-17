"""Tarea 5: confirmación/rechazo de pagos en Admin API (único camino P0 para TRANSFER)."""

import uuid

import pytest

from _common.models import Order, Payment
from _common.use_cases.order_transitions import accept_order
from tests.support.factories import auth_header, create_user_and_login, create_web_order
from tests.support.redis_helpers import count_kitchen_messages


@pytest.fixture()
def admin_token(db_session, apps, seeded):
    _, token = create_user_and_login(db_session, apps["identity"], "ADMIN")
    return token


def _states(new_session, order: dict) -> tuple[str, str]:
    with new_session() as session:
        order_row = session.get(Order, uuid.UUID(order["id"]))
        payment_row = session.get(Payment, uuid.UUID(order["payments"][0]["id"]))
        return order_row.estado, payment_row.estado


def _confirm(apps, order: dict, token: str):
    return apps["admin"].post(f"/payments/{order['payments'][0]['id']}/confirm", headers=auth_header(token))


def _reject(apps, order: dict, token: str):
    return apps["admin"].post(f"/payments/{order['payments'][0]['id']}/reject", headers=auth_header(token))


def test_confirm_requires_admin_role(db_session, apps, seeded):
    product, termino = seeded
    _, cashier_token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    order = create_web_order(apps["orders"], product, termino, "TRANSFER")

    assert _confirm(apps, order, cashier_token).status_code == 403
    assert apps["admin"].post(f"/payments/{order['payments'][0]['id']}/confirm").status_code == 401


def test_confirm_transfer_publishes_once_and_second_confirm_is_conflict(
    new_session, apps, seeded, admin_token, kitchen_pubsub
):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "TRANSFER")

    assert _confirm(apps, order, admin_token).status_code == 200
    assert _confirm(apps, order, admin_token).status_code == 409

    assert _states(new_session, order) == ("ACCEPTED", "CONFIRMED")
    assert count_kitchen_messages(kitchen_pubsub, order["id"], window=0.8) == 1


def test_confirming_cash_of_already_accepted_order_does_not_republish_to_kitchen(
    new_session, apps, seeded, admin_token, kitchen_pubsub
):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "CASH")
    with new_session() as session:
        accept_order(session, uuid.UUID(order["id"]), actor_user_id=None, actor_role="ADMIN")  # vía Telegram / caja

    assert _confirm(apps, order, admin_token).status_code == 200

    assert _states(new_session, order) == ("ACCEPTED", "CONFIRMED")
    assert count_kitchen_messages(kitchen_pubsub, order["id"], window=0.8) == 1


def test_reject_pending_transfer_rejects_order_and_never_reaches_kitchen(
    new_session, apps, seeded, admin_token, kitchen_pubsub
):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "TRANSFER")

    resp = _reject(apps, order, admin_token)

    assert resp.status_code == 200 and resp.json()["estado"] == "REJECTED"
    assert _states(new_session, order) == ("REJECTED", "REJECTED")
    assert count_kitchen_messages(kitchen_pubsub, order["id"]) == 0


def test_reject_payment_of_order_already_in_kitchen_is_conflict_and_changes_nothing(
    new_session, apps, seeded, admin_token
):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "CASH")
    with new_session() as session:
        accept_order(session, uuid.UUID(order["id"]), actor_user_id=None, actor_role="ADMIN")

    resp = _reject(apps, order, admin_token)

    assert resp.status_code == 409
    assert resp.json()["code"] == "invalid_transition"
    assert _states(new_session, order) == ("ACCEPTED", "PENDING")
