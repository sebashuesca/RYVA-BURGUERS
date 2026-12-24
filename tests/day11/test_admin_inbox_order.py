"""La bandeja del ADMIN lista primero los pedidos más nuevos: el tope de la página recorta los antiguos."""

from datetime import datetime, timedelta
from decimal import Decimal
import random

import pytest

from _common.models import Order, OrderStatusHistory
from tests.support.factories import auth_header, create_user_and_login

MAX_ORDERS_PAGE = 200
START = datetime(2026, 12, 1, 12, 0, 0)


@pytest.fixture()
def listing(apps, db_session, seeded):
    _, token = create_user_and_login(db_session, apps["identity"], "ADMIN")

    def _get(**params) -> list[str]:
        resp = apps["admin"].get("/orders", params=params, headers=auth_header(token))
        assert resp.status_code == 200, resp.text
        return [order["id"] for order in resp.json()]

    return _get


def _add_orders(db_session, count: int, *, estado: str = "PENDING") -> list[Order]:
    """Pedidos creados con 1 s de diferencia (del más antiguo al más nuevo), insertados en desorden."""
    orders = [
        Order(
            origen="WEB",
            estado=estado,
            total=Decimal("10.00"),
            idempotency_key=f"inbox-{estado}-{i}",
            status_history=[
                OrderStatusHistory(estado_anterior=None, estado_nuevo="PENDING", fecha=START + timedelta(seconds=i))
            ],
        )
        for i in range(count)
    ]
    db_session.add_all(random.Random(7).sample(orders, count))
    db_session.commit()
    return orders


def test_page_limit_drops_the_oldest_orders(listing, db_session):
    orders = _add_orders(db_session, MAX_ORDERS_PAGE + 5)
    newest_first = [str(order.id) for order in reversed(orders)]
    assert listing(estado="PENDING", origen="WEB") == newest_first[:MAX_ORDERS_PAGE]


def test_later_transitions_do_not_move_or_repeat_an_order(listing, db_session):
    orders = _add_orders(db_session, 8, estado="ACCEPTED")
    db_session.add(
        OrderStatusHistory(
            order_id=orders[0].id,
            estado_anterior="PENDING",
            estado_nuevo="ACCEPTED",
            fecha=START + timedelta(hours=1),
        )
    )
    db_session.commit()
    assert listing() == [str(order.id) for order in reversed(orders)]
