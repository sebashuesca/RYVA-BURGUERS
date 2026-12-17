"""Tarea 2: casos de uso declarar/aceptar/rechazar con guard P0 y publicación tolerante a fallos."""

import logging
import uuid

import pytest
import redis
from sqlalchemy import select

from _common.domain.errors import (
    InvalidCommandError,
    NotFoundError,
    PaymentStateConflict,
    TransferP0Violation,
)
from _common.messaging import kitchen_publisher
from _common.models import Order, OrderStatusHistory
from _common.use_cases.order_transitions import accept_order, declare_transfer_payment, reject_order
from tests.support.factories import create_web_order
from tests.support.redis_helpers import count_kitchen_messages, wait_for_kitchen_order


def _run(new_session, use_case, *args, **kwargs):
    """Ejecuta el caso de uso en una sesión propia, como lo haría un request."""
    with new_session() as session:
        return use_case(session, *args, **kwargs)


def _estado(new_session, order_id: str) -> str:
    with new_session() as session:
        return session.get(Order, uuid.UUID(order_id)).estado


@pytest.mark.parametrize("declare_first", [False, True], ids=["transfer-pending", "transfer-declared"])
def test_accept_blocks_unconfirmed_transfer(new_session, apps, seeded, kitchen_pubsub, declare_first):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "TRANSFER")
    order_id = uuid.UUID(order["id"])
    if declare_first:
        _run(new_session, declare_transfer_payment, order_id)

    with pytest.raises(TransferP0Violation):
        _run(new_session, accept_order, order_id, actor_user_id=None, actor_role="ADMIN")

    assert _estado(new_session, order["id"]) == "PENDING"
    assert count_kitchen_messages(kitchen_pubsub, order["id"]) == 0


@pytest.mark.parametrize("payment_method", ["CASH", "LOCAL_CARD", "TRANSFER"])
def test_web_order_creation_never_reaches_kitchen(apps, seeded, kitchen_pubsub, payment_method):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, payment_method)
    assert order["estado"] == "PENDING"
    assert count_kitchen_messages(kitchen_pubsub, order["id"]) == 0


def test_accept_cash_publishes_kitchen_and_records_history(new_session, apps, seeded, kitchen_pubsub):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "CASH")
    order_id = uuid.UUID(order["id"])

    accepted = _run(new_session, accept_order, order_id, actor_user_id=None, actor_role="ADMIN")

    assert accepted.estado == "ACCEPTED"
    event = wait_for_kitchen_order(kitchen_pubsub, order["id"])
    assert event is not None and event["estado"] == "ACCEPTED"
    assert event["items"][0]["cantidad"] == 1
    with new_session() as session:
        history = session.scalars(
            select(OrderStatusHistory).where(OrderStatusHistory.order_id == order_id)
        ).all()
        transitions = {(h.estado_anterior, h.estado_nuevo) for h in history}
    assert transitions == {(None, "PENDING"), ("PENDING", "ACCEPTED")}


def test_accept_survives_redis_outage(new_session, apps, seeded, monkeypatch, caplog):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "CASH")

    def _redis_down():
        raise redis.ConnectionError("redis caído (simulado)")

    monkeypatch.setattr(kitchen_publisher, "get_redis_client", _redis_down)
    with caplog.at_level(logging.WARNING, logger="ryva.kitchen_publisher"):
        accepted = _run(new_session, accept_order, uuid.UUID(order["id"]), actor_user_id=None, actor_role="ADMIN")

    assert accepted.estado == "ACCEPTED"
    assert _estado(new_session, order["id"]) == "ACCEPTED"
    assert any("cocina" in rec.getMessage() for rec in caplog.records)


def test_declare_is_idempotent_and_rejects_non_transfer(new_session, apps, seeded):
    product, termino = seeded
    transfer = create_web_order(apps["orders"], product, termino, "TRANSFER")
    cash = create_web_order(apps["orders"], product, termino, "CASH")

    first = _run(new_session, declare_transfer_payment, uuid.UUID(transfer["id"]))
    second = _run(new_session, declare_transfer_payment, uuid.UUID(transfer["id"]))
    assert first.id == second.id and second.estado == "DECLARED"
    assert _estado(new_session, transfer["id"]) == "PENDING"

    with pytest.raises(InvalidCommandError):
        _run(new_session, declare_transfer_payment, uuid.UUID(cash["id"]))


def test_declare_after_reject_is_conflict(new_session, apps, seeded):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "TRANSFER")

    rejected = _run(new_session, reject_order, uuid.UUID(order["id"]), actor_user_id=None)
    assert rejected.estado == "REJECTED"
    assert all(p.estado == "REJECTED" for p in rejected.payments)

    with pytest.raises(PaymentStateConflict):
        _run(new_session, declare_transfer_payment, uuid.UUID(order["id"]))


def test_missing_order_is_not_found(new_session):
    with pytest.raises(NotFoundError):
        _run(new_session, accept_order, uuid.uuid4(), actor_user_id=None, actor_role="ADMIN")
