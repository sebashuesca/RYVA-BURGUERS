"""Día 3: persistencia, precios en servidor, reglas de modificadores e idempotencia de pedidos."""

from decimal import Decimal
import uuid

from sqlalchemy import func, select

from _common.models import Order, OrderItem, OrderItemModifier, OrderStatusHistory, OutboxEvent, Payment
from backend.scripts.seed_demo import seed_demo_data
from tests.support.day3_helpers import get_seeded_product_and_modifiers

def test_order_full_persistence_with_modifiers(db_session, apps):
    seed_demo_data(db_session)
    refs = get_seeded_product_and_modifiers(db_session)

    idem_key = f"order-persist-{uuid.uuid4()}"
    payload = {
        "origen": "WEB",
        "payment_method": "TRANSFER",
        "tiempo_estimado": 25,
        "idempotency_key": idem_key,
        "items": [
            {
                "product_id": str(refs["product"].id),
                "cantidad": 2,
                "notas": "Sin cebolla",
                "modifier_ids": [
                    str(refs["termino_medio"].id),
                    str(refs["tocino"].id),
                    str(refs["queso"].id),
                ],
            }
        ],
    }

    resp = apps["orders"].post("/orders", json=payload)
    assert resp.status_code == 201
    body = resp.json()
    order_id = uuid.UUID(body["id"])

    # (125.00 + 0.00 + 28.00 + 22.00) * 2 = 350.00
    expected_total = Decimal("350.00")
    assert Decimal(body["total"]) == expected_total

    db_session.expire_all()
    db_session.rollback()
    db_order = db_session.get(Order, order_id)
    assert db_order is not None
    assert db_order.estado == "PENDING"
    assert db_order.origen == "WEB"
    assert db_order.total == expected_total
    assert db_order.idempotency_key == idem_key

    db_items = db_session.scalars(select(OrderItem).where(OrderItem.order_id == order_id)).all()
    assert len(db_items) == 1
    assert db_items[0].nombre_snapshot == "RYVA Clasica"
    assert db_items[0].precio_snapshot == Decimal("125.00")
    assert db_items[0].cantidad == 2

    db_item_mods = db_session.scalars(
        select(OrderItemModifier).where(OrderItemModifier.order_item_id == db_items[0].id)
    ).all()
    assert len(db_item_mods) == 3
    assert sorted(m.precio_snapshot for m in db_item_mods) == [
        Decimal("0.00"),
        Decimal("22.00"),
        Decimal("28.00"),
    ]

    db_payment = db_session.scalar(select(Payment).where(Payment.order_id == order_id))
    assert db_payment is not None
    assert db_payment.metodo == "TRANSFER"
    assert db_payment.estado == "PENDING"
    assert db_payment.monto == expected_total

    db_history = db_session.scalars(
        select(OrderStatusHistory).where(OrderStatusHistory.order_id == order_id)
    ).all()
    assert len(db_history) == 1
    assert db_history[0].estado_anterior is None
    assert db_history[0].estado_nuevo == "PENDING"

    db_outbox = db_session.scalars(
        select(OutboxEvent).where(OutboxEvent.order_id == order_id)
    ).all()
    assert len(db_outbox) == 1
    assert db_outbox[0].evento == "ORDER_CREATED"
    assert db_outbox[0].procesado_en is None
    assert db_outbox[0].payload["total"] == "350.00"


def test_order_server_side_price_integrity_ignores_tampered_client_prices(db_session, apps):
    seed_demo_data(db_session)
    refs = get_seeded_product_and_modifiers(db_session)

    tampered_payload = {
        "origen": "WEB",
        "payment_method": "CASH",
        "total": "0.01",
        "monto": "0.01",
        "idempotency_key": f"tamper-{uuid.uuid4()}",
        "items": [
            {
                "product_id": str(refs["product"].id),
                "cantidad": 1,
                "precio": "0.01",
                "precio_snapshot": "0.01",
                "modifiers": [
                    {"modifier_id": str(refs["termino_medio"].id), "precio_snapshot": "0.01"},
                    {"modifier_id": str(refs["tocino"].id), "precio_snapshot": "0.01"},
                ],
            }
        ],
    }

    resp = apps["orders"].post("/orders", json=tampered_payload)
    assert resp.status_code == 201
    order_id = uuid.UUID(resp.json()["id"])

    # Real price: 125.00 + 0.00 + 28.00 = 153.00
    expected = Decimal("153.00")
    db_session.expire_all()
    db_session.rollback()
    db_order = db_session.get(Order, order_id)
    db_payment = db_session.scalar(select(Payment).where(Payment.order_id == order_id))
    assert db_order is not None and db_order.total == expected
    assert db_payment is not None and db_payment.monto == expected


def test_order_rejects_modifier_minimo_and_maximo_violations(db_session, apps):
    seed_demo_data(db_session)
    refs = get_seeded_product_and_modifiers(db_session)

    # 1) Falta grupo obligatorio (Termino de carne minimo=1)
    missing_min = {
        "origen": "WEB",
        "payment_method": "CASH",
        "idempotency_key": f"min-fail-{uuid.uuid4()}",
        "items": [
            {
                "product_id": str(refs["product"].id),
                "cantidad": 1,
                "modifier_ids": [str(refs["tocino"].id)],
            }
        ],
    }
    resp_min = apps["orders"].post("/orders", json=missing_min)
    assert resp_min.status_code == 422

    # 2) Excede maximo=1 en Termino de carne
    exceed_max_1 = {
        "origen": "WEB",
        "payment_method": "CASH",
        "idempotency_key": f"max1-fail-{uuid.uuid4()}",
        "items": [
            {
                "product_id": str(refs["product"].id),
                "cantidad": 1,
                "modifier_ids": [str(refs["termino_medio"].id), str(refs["bien_cocida"].id)],
            }
        ],
    }
    resp_max1 = apps["orders"].post("/orders", json=exceed_max_1)
    assert resp_max1.status_code == 422

    # 3) Excede maximo=3 en Extras de burger (envía 4 extras)
    exceed_max_3 = {
        "origen": "WEB",
        "payment_method": "CASH",
        "idempotency_key": f"max3-fail-{uuid.uuid4()}",
        "items": [
            {
                "product_id": str(refs["product"].id),
                "cantidad": 1,
                "modifier_ids": [
                    str(refs["termino_medio"].id),
                    str(refs["tocino"].id),
                    str(refs["queso"].id),
                    str(refs["carne_extra"].id),
                    str(refs["guacamole"].id),
                ],
            }
        ],
    }
    resp_max3 = apps["orders"].post("/orders", json=exceed_max_3)
    assert resp_max3.status_code == 422

    db_session.expire_all()
    db_session.rollback()
    assert (db_session.scalar(select(func.count(Order.id))) or 0) == 0


def test_order_idempotency_does_not_duplicate_records(db_session, apps):
    seed_demo_data(db_session)
    refs = get_seeded_product_and_modifiers(db_session)

    idem_key = f"idem-replay-{uuid.uuid4()}"
    payload = {
        "origen": "WEB",
        "payment_method": "LOCAL_CARD",
        "idempotency_key": idem_key,
        "items": [
            {
                "product_id": str(refs["product"].id),
                "cantidad": 1,
                "modifier_ids": [str(refs["termino_medio"].id)],
            }
        ],
    }

    first_resp = apps["orders"].post("/orders", json=payload)
    second_resp = apps["orders"].post("/orders", json=payload)

    assert first_resp.status_code == 201
    assert second_resp.status_code == 200
    assert first_resp.json()["id"] == second_resp.json()["id"]

    db_session.expire_all()
    db_session.rollback()
    assert (db_session.scalar(select(func.count(Order.id))) or 0) == 1
    assert (db_session.scalar(select(func.count(Payment.id))) or 0) == 1
    assert (db_session.scalar(select(func.count(OrderStatusHistory.id))) or 0) == 1
    assert (db_session.scalar(select(func.count(OutboxEvent.id))) or 0) == 1
