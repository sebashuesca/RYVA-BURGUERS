"""Día 6, Tarea 1: contrato actual del alta de pedidos (errores, textos y recálculo de precios)."""

from decimal import Decimal
import uuid

import pytest
from sqlalchemy import func, select

from _common.models import Modifier, Order, Product
from tests.support.factories import auth_header, create_user_and_login, order_payload


def _modifier(db_session, nombre: str) -> Modifier:
    mod = db_session.scalar(select(Modifier).where(Modifier.nombre == nombre))
    assert mod is not None
    return mod


@pytest.fixture()
def post_order(db_session, apps):
    """Envía el mismo payload por el flujo web o por /pos (personal autenticado)."""
    staff_token = {}

    def _post(flow: str, payload: dict):
        if flow == "web":
            return apps["orders"].post("/orders", json=payload)
        if "token" not in staff_token:
            staff_token["token"] = create_user_and_login(db_session, apps["identity"], "CASHIER")[1]
        return apps["orders"].post("/pos", json=payload, headers=auth_header(staff_token["token"]))

    return _post


FLOWS = ["web", "pos"]


def _assert_error(resp, status_code: int, detail: str) -> None:
    assert resp.status_code == status_code, resp.text
    assert resp.json()["detail"] == detail


@pytest.mark.parametrize("flow", FLOWS)
def test_unknown_product_is_404(post_order, seeded, flow):
    product, termino = seeded
    payload = order_payload(product, termino)
    missing = uuid.uuid4()
    payload["items"][0]["product_id"] = str(missing)

    _assert_error(post_order(flow, payload), 404, f"Producto no encontrado: {missing}")


@pytest.mark.parametrize("flow", FLOWS)
def test_unavailable_product_is_422(db_session, post_order, seeded, flow):
    product, termino = seeded
    db_session.get(Product, product.id).disponible = False
    db_session.commit()

    _assert_error(post_order(flow, order_payload(product, termino)), 422, "El producto 'RYVA Clasica' no está disponible")


@pytest.mark.parametrize("flow", FLOWS)
def test_duplicated_modifier_across_both_fields_is_422(post_order, seeded, flow):
    product, termino = seeded
    payload = order_payload(product, termino)
    payload["items"][0]["modifiers"] = [{"modifier_id": str(termino.id), "precio_extra": "0"}]

    _assert_error(post_order(flow, payload), 422, "No se permiten modificadores duplicados en un mismo item")


@pytest.mark.parametrize("flow", FLOWS)
def test_modifier_from_another_product_is_422(db_session, post_order, seeded, flow):
    product, termino = seeded
    papas = _modifier(db_session, "Papas francesas")
    payload = order_payload(product, termino)
    payload["items"][0]["modifier_ids"].append(str(papas.id))

    _assert_error(post_order(flow, payload), 422, f"Modificador {papas.id} no válido para el producto 'RYVA Clasica'")


@pytest.mark.parametrize("flow", FLOWS)
def test_group_range_violation_is_422(post_order, seeded, flow):
    product, termino = seeded
    payload = order_payload(product, termino)
    payload["items"][0]["modifier_ids"] = []

    _assert_error(
        post_order(flow, payload),
        422,
        "El grupo 'Termino de carne' del producto 'RYVA Clasica' requiere entre 1 y 1 opciones (recibidas: 0)",
    )


def test_rejected_orders_persist_nothing(db_session, new_session, post_order, seeded):
    product, termino = seeded
    payload = order_payload(product, termino)
    payload["items"][0]["modifier_ids"] = []
    for flow in FLOWS:
        assert post_order(flow, payload).status_code == 422

    with new_session() as session:
        assert session.scalar(select(func.count(Order.id))) == 0


@pytest.mark.parametrize("flow", FLOWS)
def test_server_recomputes_prices_ignoring_client_values(db_session, post_order, seeded, flow):
    product, termino = seeded
    tocino = _modifier(db_session, "Tocino ahumado")
    payload = order_payload(product, termino, cantidad=2)
    payload["total"] = "1.00"
    payload["items"][0]["precio"] = "0.01"
    payload["items"][0]["modifier_ids"].append(str(tocino.id))

    resp = post_order(flow, payload)

    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert Decimal(body["total"]) == Decimal("306.00")  # (125 + 0 + 28) * 2
    (item,) = body["items"]
    assert (Decimal(item["precio_snapshot"]), item["cantidad"], item["nombre_snapshot"]) == (Decimal("125.00"), 2, "RYVA Clasica")
    assert sorted(Decimal(m["precio_snapshot"]) for m in item["modifiers"]) == [Decimal("0.00"), Decimal("28.00")]
    assert Decimal(body["payments"][0]["monto"]) == Decimal("306.00")
