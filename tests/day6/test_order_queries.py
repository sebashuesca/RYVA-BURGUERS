"""Día 6, Tarea 4: lecturas públicas de pedidos vía casos de uso (por id y por idempotency_key)."""

import uuid

from tests.support.factories import create_web_order


def test_get_order_by_id_and_by_idempotency_key(apps, seeded):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "CASH")

    by_id = apps["orders"].get(f"/orders/{order['id']}")
    by_key = apps["orders"].get(f"/orders/by-idempotency/{order['idempotency_key']}")

    assert by_id.status_code == 200 and by_id.json()["id"] == order["id"]
    assert by_key.status_code == 200 and by_key.json()["id"] == order["id"]


def test_unknown_orders_are_404(apps, seeded):
    by_id = apps["orders"].get(f"/orders/{uuid.uuid4()}")
    by_key = apps["orders"].get("/orders/by-idempotency/no-existe-1234")

    for resp in (by_id, by_key):
        assert resp.status_code == 404
        assert resp.json() == {"detail": "Pedido no encontrado", "code": "not_found"}
