"""Tarea 3 (Día 5): cola del KDS — solo pedidos listos para cocinar, FIFO por aceptación."""

import uuid

import pytest

from _common.use_cases.order_transitions import reject_order
from tests.support.factories import auth_header, create_user_and_login, create_web_order, order_token_header
from tests.support.kitchen_helpers import accept_web_order, create_pos_order, force_order_state


@pytest.fixture()
def staff(db_session, apps, seeded):
    return {role: create_user_and_login(db_session, apps["identity"], role)[1] for role in ("ADMIN", "CASHIER", "KITCHEN")}


def _queue(apps, token):
    resp = apps["kitchen"].get("/tickets", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_queue_shows_only_orders_ready_to_cook_in_fifo_order(new_session, apps, seeded, staff):
    product, termino = seeded
    orders, admin = apps["orders"], apps["admin"]

    # Nunca deben aparecer
    web_pending_cash = create_web_order(orders, product, termino, "CASH")
    web_pending_transfer = create_web_order(orders, product, termino, "TRANSFER")
    web_declared_transfer = create_web_order(orders, product, termino, "TRANSFER")
    orders.post(f"/orders/{web_declared_transfer['id']}/payment/declare", headers=order_token_header(web_declared_transfer))
    pos_transfer = create_pos_order(orders, staff["CASHIER"], product, termino, "TRANSFER")
    inconsistent_transfer = create_web_order(orders, product, termino, "TRANSFER")
    force_order_state(new_session, inconsistent_transfer["id"], "ACCEPTED")  # pago sigue PENDING
    rejected = create_web_order(orders, product, termino, "CASH")
    with new_session() as session:
        reject_order(session, uuid.UUID(rejected["id"]), actor_user_id=None)
    delivered = create_pos_order(orders, staff["CASHIER"], product, termino, "CASH")
    force_order_state(new_session, delivered["id"], "DELIVERED")

    # Deben aparecer, en este orden de aceptación
    first = create_web_order(orders, product, termino, "CASH")
    accept_web_order(new_session, first["id"])
    second = create_pos_order(orders, staff["CASHIER"], product, termino, "LOCAL_CARD")
    third = create_web_order(orders, product, termino, "TRANSFER")
    assert admin.post(f"/payments/{third['payments'][0]['id']}/confirm", headers=auth_header(staff["ADMIN"])).status_code == 200

    tickets = _queue(apps, staff["KITCHEN"])

    assert [t["order_id"] for t in tickets] == [first["id"], second["id"], third["id"]]
    hidden = {
        web_pending_cash["id"],
        web_pending_transfer["id"],
        web_declared_transfer["id"],
        pos_transfer["id"],
        inconsistent_transfer["id"],
        rejected["id"],
        delivered["id"],
    }
    assert hidden.isdisjoint(t["order_id"] for t in tickets)


def test_ticket_shows_what_the_cook_needs(apps, seeded, staff):
    product, termino = seeded
    order = create_pos_order(apps["orders"], staff["CASHIER"], product, termino, "CASH")

    (ticket,) = _queue(apps, staff["KITCHEN"])

    assert ticket["order_id"] == order["id"]
    assert (ticket["origen"], ticket["estado"], ticket["total"]) == ("POS", "ACCEPTED", order["total"])
    assert ticket["aceptado_en"] is not None
    assert ticket["items"] == [
        {"nombre": "RYVA Clasica", "cantidad": 1, "notas": None, "modificadores": [termino.nombre]}
    ]


@pytest.mark.parametrize("role", ["KITCHEN", "CASHIER", "ADMIN"])
def test_queue_is_visible_to_staff_roles(apps, staff, role):
    assert apps["kitchen"].get("/tickets", headers=auth_header(staff[role])).status_code == 200


def test_queue_requires_authentication(apps):
    assert apps["kitchen"].get("/tickets").status_code == 401
