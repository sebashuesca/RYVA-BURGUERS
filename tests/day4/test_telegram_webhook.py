"""
Tarea 4: webhook de Telegram.
- Autenticación del webhook (secret token): 503/401/403.
- Todo rechazo posterior (operador, comando, P0, transición) responde 200 con ok=false,
  porque Telegram reintenta cualquier respuesta no-2xx y bloquearía la cola de updates.
"""

import secrets
import uuid

import pytest

from _common.models import Order
from tests.support.factories import auth_header, create_user_and_login, create_web_order, order_token_header
from tests.support.redis_helpers import count_kitchen_messages, wait_for_kitchen_order
from tests.support.telegram_simulator import TelegramBotSimulator

ADMIN_CHAT = "888111222"


@pytest.fixture()
def webhook_secret(monkeypatch):
    secret = secrets.token_urlsafe(16)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", secret)
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", ADMIN_CHAT)
    return secret


def _send(apps, data: str, *, secret: str | None, chat: str = ADMIN_CHAT):
    payload, headers = TelegramBotSimulator.build_callback_update(
        data, chat_id=chat, from_id=chat, secret_token=secret
    )
    return apps["notifications"].post("/webhook/telegram", json=payload, headers=headers)


def _estado(new_session, order_id: str) -> str:
    with new_session() as session:
        return session.get(Order, uuid.UUID(order_id)).estado


def test_webhook_secret_is_enforced(apps, seeded, webhook_secret, monkeypatch):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "CASH")

    assert _send(apps, f"approve:{order['id']}", secret=None).status_code == 401
    assert _send(apps, f"approve:{order['id']}", secret="incorrecto").status_code == 403

    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET")
    assert _send(apps, f"approve:{order['id']}", secret=webhook_secret).status_code == 503


def test_unauthorized_operator_is_acknowledged_without_side_effects(new_session, apps, seeded, webhook_secret):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "CASH")

    resp = _send(apps, f"approve:{order['id']}", secret=webhook_secret, chat="999999999")

    assert resp.status_code == 200
    assert resp.json() == {"ok": False, "reason": "operator_not_authorized"}
    assert _estado(new_session, order["id"]) == "PENDING"


def test_authorized_operator_approves_cash_order_to_kitchen(new_session, apps, seeded, webhook_secret, kitchen_pubsub):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "CASH")

    resp = _send(apps, f"approve:{order['id']}", secret=webhook_secret)

    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True and body["action"] == "approved"
    assert body["order"]["estado"] == "ACCEPTED"
    assert wait_for_kitchen_order(kitchen_pubsub, order["id"]) is not None

    again = _send(apps, f"approve:{order['id']}", secret=webhook_secret)
    assert again.status_code == 200
    assert again.json()["ok"] is False and again.json()["reason"] == "invalid_transition"


def test_authorized_operator_rejects_order(new_session, apps, seeded, webhook_secret):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "LOCAL_CARD")

    resp = _send(apps, f"reject:{order['id']}", secret=webhook_secret)

    assert resp.status_code == 200 and resp.json()["action"] == "rejected"
    assert _estado(new_session, order["id"]) == "REJECTED"


@pytest.mark.parametrize(
    "data",
    ["approve:no-es-uuid", f"despachar:{uuid.uuid4()}", "sin-separador"],
)
def test_malformed_commands_are_acknowledged_as_invalid(apps, webhook_secret, data):
    resp = _send(apps, data, secret=webhook_secret)
    assert resp.status_code == 200
    assert resp.json()["ok"] is False and resp.json()["reason"] == "invalid_command"


def test_non_callback_update_is_acknowledged_as_invalid(apps, webhook_secret):
    resp = apps["notifications"].post(
        "/webhook/telegram",
        json={"update_id": 1, "edited_channel_post": {}},
        headers={"X-Telegram-Bot-Api-Secret-Token": webhook_secret},
    )
    assert resp.status_code == 200 and resp.json()["reason"] == "invalid_command"


def test_unknown_order_is_acknowledged_as_not_found(apps, webhook_secret):
    resp = _send(apps, f"approve:{uuid.uuid4()}", secret=webhook_secret)
    assert resp.status_code == 200 and resp.json()["reason"] == "not_found"


@pytest.mark.parametrize("declare_first", [False, True], ids=["transfer-pending", "transfer-declared"])
def test_p0_transfer_cannot_be_approved_from_telegram_only_admin_api(
    db_session, new_session, apps, seeded, webhook_secret, kitchen_pubsub, declare_first
):
    product, termino = seeded
    admin_user, admin_token = create_user_and_login(db_session, apps["identity"], "ADMIN")
    order = create_web_order(apps["orders"], product, termino, "TRANSFER")
    payment_id = order["payments"][0]["id"]
    if declare_first:
        declared = apps["orders"].post(f"/orders/{order['id']}/payment/declare", headers=order_token_header(order))
        assert declared.status_code == 200 and declared.json()["estado"] == "DECLARED"

    blocked = _send(apps, f"approve:{order['id']}", secret=webhook_secret)

    assert blocked.status_code == 200
    assert blocked.json()["ok"] is False
    assert blocked.json()["reason"] == "transfer_requires_admin"
    assert _estado(new_session, order["id"]) == "PENDING"
    assert count_kitchen_messages(kitchen_pubsub, order["id"]) == 0

    confirm = apps["admin"].post(f"/payments/{payment_id}/confirm", headers=auth_header(admin_token))
    assert confirm.status_code == 200
    assert confirm.json()["estado"] == "CONFIRMED"
    assert confirm.json()["confirmado_por"] == str(admin_user.id)
    assert _estado(new_session, order["id"]) == "ACCEPTED"
    event = wait_for_kitchen_order(kitchen_pubsub, order["id"])
    assert event is not None and event["estado"] == "ACCEPTED"
