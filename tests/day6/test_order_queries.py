"""Día 6, Tarea 4: lecturas de pedidos vía casos de uso (por id y por idempotency_key).

Día 7: la lectura por id exige el token de seguimiento y la de idempotency_key exige personal.
"""

import uuid

from tests.support.factories import auth_header, create_user_and_login, order_payload, order_token_header


def test_get_order_by_id_and_by_idempotency_key(db_session, apps, seeded):
    product, termino = seeded
    _, cashier_token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    key = f"test-{uuid.uuid4()}"
    created = apps["orders"].post("/orders", json=order_payload(product, termino, idempotency_key=key))
    assert created.status_code == 201, created.text
    order = created.json()

    by_id = apps["orders"].get(f"/orders/{order['id']}", headers=order_token_header(order))
    by_key = apps["orders"].get(f"/orders/by-idempotency/{key}", headers=auth_header(cashier_token))

    assert by_id.status_code == 200 and by_id.json()["id"] == order["id"]
    assert by_key.status_code == 200 and by_key.json()["id"] == order["id"]


def test_unknown_orders_are_404(db_session, apps, seeded):
    _, cashier_token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    by_id = apps["orders"].get(f"/orders/{uuid.uuid4()}")
    by_key = apps["orders"].get("/orders/by-idempotency/no-existe-1234", headers=auth_header(cashier_token))

    for resp in (by_id, by_key):
        assert resp.status_code == 404
        assert resp.json() == {"detail": "Pedido no encontrado", "code": "not_found"}
