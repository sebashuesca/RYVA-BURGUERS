"""Día 7, Tarea 3: lecturas públicas de pedidos solo con token de seguimiento, dueño o personal."""

import hashlib
import uuid

import pytest

from _common.models import Order
from tests.support.factories import (
    auth_header,
    create_user_and_login,
    create_web_order,
    order_payload,
    order_token_header,
)

NOT_FOUND = {"detail": "Pedido no encontrado", "code": "not_found"}
INTERNAL_FIELDS = ("user_id", "idempotency_key", "status_history")


@pytest.fixture()
def web_order(apps, seeded):
    product, termino = seeded
    return create_web_order(apps["orders"], product, termino, "TRANSFER")


def _create_as(apps, seeded, token: str, **overrides) -> dict:
    product, termino = seeded
    resp = apps["orders"].post("/orders", json=order_payload(product, termino, **overrides), headers=auth_header(token))
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_create_returns_tracking_token_once(apps, web_order):
    token = web_order["tracking_token"]
    assert isinstance(token, str) and len(token) >= 32

    fetched = apps["orders"].get(f"/orders/{web_order['id']}", headers=order_token_header(web_order))
    assert fetched.status_code == 200
    assert "tracking_token" not in fetched.json()


def test_get_with_token_returns_public_view_without_internal_fields(apps, web_order):
    resp = apps["orders"].get(f"/orders/{web_order['id']}", headers=order_token_header(web_order))

    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == web_order["id"] and body["estado"] == "PENDING"
    for field in INTERNAL_FIELDS:
        assert field not in body and field not in web_order
    (payment,) = body["payments"]
    assert (payment["metodo"], payment["estado"]) == ("TRANSFER", "PENDING")
    assert "confirmado_por" not in payment and "confirmado_en" not in payment


def test_get_without_token_is_404(apps, web_order):
    resp = apps["orders"].get(f"/orders/{web_order['id']}")
    assert resp.status_code == 404 and resp.json() == NOT_FOUND


def test_get_with_wrong_token_is_404(apps, web_order):
    resp = apps["orders"].get(f"/orders/{web_order['id']}", headers={"X-Order-Token": "no-es-el-token-" + uuid.uuid4().hex})
    assert resp.status_code == 404 and resp.json() == NOT_FOUND


def test_owner_sees_order_without_token(db_session, apps, seeded):
    _, owner_token = create_user_and_login(db_session, apps["identity"], "CUSTOMER")
    order = _create_as(apps, seeded, owner_token)

    resp = apps["orders"].get(f"/orders/{order['id']}", headers=auth_header(owner_token))
    assert resp.status_code == 200 and resp.json()["id"] == order["id"]


def test_other_customer_gets_404(db_session, apps, seeded):
    _, owner_token = create_user_and_login(db_session, apps["identity"], "CUSTOMER")
    _, other_token = create_user_and_login(db_session, apps["identity"], "CUSTOMER")
    order = _create_as(apps, seeded, owner_token)

    resp = apps["orders"].get(f"/orders/{order['id']}", headers=auth_header(other_token))
    assert resp.status_code == 404 and resp.json() == NOT_FOUND


@pytest.mark.parametrize("role", ["ADMIN", "CASHIER", "KITCHEN"])
def test_staff_sees_order_without_token(db_session, apps, web_order, role):
    _, staff_token = create_user_and_login(db_session, apps["identity"], role)

    resp = apps["orders"].get(f"/orders/{web_order['id']}", headers=auth_header(staff_token))
    assert resp.status_code == 200 and resp.json()["id"] == web_order["id"]


def test_declare_requires_token(apps, web_order):
    url = f"/orders/{web_order['id']}/payment/declare"

    anonymous = apps["orders"].post(url)
    assert anonymous.status_code == 404 and anonymous.json() == NOT_FOUND

    declared = apps["orders"].post(url, headers=order_token_header(web_order))
    assert declared.status_code == 200 and declared.json()["estado"] == "DECLARED"
    assert "confirmado_por" not in declared.json()

    after = apps["orders"].get(f"/orders/{web_order['id']}", headers=order_token_header(web_order))
    assert after.json()["estado"] == "PENDING"


def test_by_idempotency_requires_staff(db_session, apps, seeded):
    product, termino = seeded
    key = "idem-staff-" + uuid.uuid4().hex
    assert apps["orders"].post("/orders", json=order_payload(product, termino, idempotency_key=key)).status_code == 201
    _, customer_token = create_user_and_login(db_session, apps["identity"], "CUSTOMER")
    _, cashier_token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    url = f"/orders/by-idempotency/{key}"

    assert apps["orders"].get(url).status_code == 401
    assert apps["orders"].get(url, headers=auth_header(customer_token)).status_code == 403
    staff_view = apps["orders"].get(url, headers=auth_header(cashier_token))
    assert staff_view.status_code == 200 and staff_view.json()["idempotency_key"] == key


def test_idempotent_replay_omits_tracking_token(db_session, apps, seeded):
    product, termino = seeded
    _, owner_token = create_user_and_login(db_session, apps["identity"], "CUSTOMER")
    _, other_token = create_user_and_login(db_session, apps["identity"], "CUSTOMER")
    payload = order_payload(product, termino)

    first = apps["orders"].post("/orders", json=payload, headers=auth_header(owner_token))
    replay = apps["orders"].post("/orders", json=payload, headers=auth_header(owner_token))
    foreign = apps["orders"].post("/orders", json=payload, headers=auth_header(other_token))

    assert (first.status_code, replay.status_code, foreign.status_code) == (201, 200, 200)
    assert first.json()["tracking_token"]
    for resp in (replay, foreign):
        body = resp.json()
        assert body["id"] == first.json()["id"] and body["tracking_token"] is None
        for field in INTERNAL_FIELDS:
            assert field not in body


def test_idempotency_key_shorter_than_16_is_422(apps, seeded):
    product, termino = seeded
    resp = apps["orders"].post("/orders", json=order_payload(product, termino, idempotency_key="x" * 15))
    assert resp.status_code == 422


def test_pos_origin_errors_keep_texts_and_codes(db_session, apps, seeded):
    product, termino = seeded
    _, kitchen_token = create_user_and_login(db_session, apps["identity"], "KITCHEN")
    payload = order_payload(product, termino, origen="POS")

    anonymous = apps["orders"].post("/orders", json=payload)
    forbidden = apps["orders"].post("/orders", json=payload, headers=auth_header(kitchen_token))

    assert anonymous.status_code == 401
    assert anonymous.json() == {"detail": "Autenticación requerida para pedidos POS", "code": "authentication_required"}
    assert forbidden.status_code == 403
    assert forbidden.json() == {"detail": "Rol insuficiente para registrar pedidos POS", "code": "forbidden"}


def test_tracking_token_not_stored_in_plaintext(new_session, web_order):
    token = web_order["tracking_token"]
    with new_session() as session:
        stored = session.get(Order, uuid.UUID(web_order["id"])).tracking_token_hash

    assert stored != token and len(stored) == 64
    assert stored == hashlib.sha256(token.encode()).hexdigest()
