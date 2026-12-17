"""Día 8, Tarea 1: solo el ADMIN acepta pedidos web públicos (el CASHIER opera el POS)."""

import secrets
import uuid

from _common.models import Order
from tests.support.factories import auth_header, create_user_and_login, create_web_order
from tests.support.redis_helpers import count_kitchen_messages, wait_for_kitchen_order
from tests.support.telegram_simulator import TelegramBotSimulator

ADMIN_CHAT = "888111222"


def _estado(new_session, order_id: str) -> str:
    with new_session() as session:
        return session.get(Order, uuid.UUID(order_id)).estado


def test_cashier_cannot_accept_web_order(db_session, new_session, apps, seeded, kitchen_pubsub):
    product, termino = seeded
    _, cashier_token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    order = create_web_order(apps["orders"], product, termino, "CASH")

    resp = apps["orders"].post(f"/orders/{order['id']}/accept", headers=auth_header(cashier_token))

    assert resp.status_code == 403
    assert resp.json()["code"] == "web_order_requires_admin"
    assert _estado(new_session, order["id"]) == "PENDING"
    assert count_kitchen_messages(kitchen_pubsub, order["id"]) == 0


def test_admin_accepts_web_cash_order(db_session, apps, seeded, kitchen_pubsub):
    product, termino = seeded
    _, admin_token = create_user_and_login(db_session, apps["identity"], "ADMIN")
    order = create_web_order(apps["orders"], product, termino, "CASH")

    resp = apps["orders"].post(f"/orders/{order['id']}/accept", headers=auth_header(admin_token))

    assert resp.status_code == 200 and resp.json()["estado"] == "ACCEPTED"
    assert wait_for_kitchen_order(kitchen_pubsub, order["id"]) is not None


def test_telegram_accept_still_works(apps, seeded, monkeypatch, kitchen_pubsub):
    product, termino = seeded
    secret = secrets.token_urlsafe(16)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", secret)
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", ADMIN_CHAT)
    order = create_web_order(apps["orders"], product, termino, "CASH")
    payload, headers = TelegramBotSimulator.build_callback_update(
        f"approve:{order['id']}", chat_id=ADMIN_CHAT, from_id=ADMIN_CHAT, secret_token=secret
    )

    resp = apps["notifications"].post("/webhook/telegram", json=payload, headers=headers)

    assert resp.status_code == 200
    assert resp.json()["ok"] is True and resp.json()["order"]["estado"] == "ACCEPTED"
    assert wait_for_kitchen_order(kitchen_pubsub, order["id"]) is not None
