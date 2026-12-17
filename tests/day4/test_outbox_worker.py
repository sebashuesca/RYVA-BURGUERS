"""Tarea 4: Outbox worker (FIFO, commit por evento, reintentos 429/5xx, SKIP LOCKED, sin fugas de token)."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import secrets
import uuid

import httpx
import pytest
from sqlalchemy import select

from _common.models import NotificationAttempt, OutboxEvent
from tests.support.factories import create_web_order
from tests.support.telegram_simulator import QueuedResponse, TelegramBotSimulator


@pytest.fixture()
def telegram_env(monkeypatch):
    token = f"sim-{secrets.token_urlsafe(12)}"
    monkeypatch.setenv("NOTIFICATION_MODE", "telegram")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "777000111")
    return token


@pytest.fixture()
def simulator(telegram_env, monkeypatch):
    with TelegramBotSimulator(expected_bot_token=telegram_env) as sim:
        monkeypatch.setenv("TELEGRAM_API_BASE_URL", sim.base_url)
        yield sim


def _event_and_attempts(new_session, order_id: str) -> tuple[OutboxEvent, list[NotificationAttempt]]:
    with new_session() as session:
        event = session.scalar(select(OutboxEvent).where(OutboxEvent.order_id == uuid.UUID(order_id)))
        assert event is not None
        attempts = session.scalars(
            select(NotificationAttempt)
            .where(NotificationAttempt.event_id == event.id)
            .order_by(NotificationAttempt.fecha.asc())
        ).all()
        return event, list(attempts)


def test_retries_429_and_503_then_sends_and_logs_attempts_in_order(
    db_session, new_session, apps, seeded, outbox, simulator, telegram_env
):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "CASH")
    simulator.enqueue_responses(
        [
            QueuedResponse(429, {"ok": False, "parameters": {"retry_after": 0.02}}, {"Retry-After": "0.02"}),
            QueuedResponse(503, {"ok": False, "description": "Service Unavailable"}),
            QueuedResponse(200, {"ok": True, "result": {"message_id": 1}}),
        ]
    )

    with new_session() as session:
        processed = outbox.process_outbox_batch(session, max_retries=4, base_backoff=0.01)

    assert processed == 1
    assert len(simulator.requests) == 3
    event, attempts = _event_and_attempts(new_session, order["id"])
    assert event.procesado_en is not None
    assert [a.estado for a in attempts] == ["RETRYING", "RETRYING", "SENT"]
    assert "429" in attempts[0].detalle and "503" in attempts[1].detalle and "200" in attempts[2].detalle
    assert all(telegram_env not in (a.detalle or "") for a in attempts)


def test_marks_failed_when_retries_exhausted(new_session, apps, seeded, outbox, simulator):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "CASH")
    simulator.enqueue_responses([QueuedResponse(503, {"ok": False})] * 3)

    with new_session() as session:
        outbox.process_outbox_batch(session, max_retries=3, base_backoff=0.01)

    event, attempts = _event_and_attempts(new_session, order["id"])
    assert event.procesado_en is not None
    assert [a.estado for a in attempts] == ["RETRYING", "RETRYING", "FAILED"]
    assert "max retries exhausted" in attempts[-1].detalle


def test_non_retryable_4xx_fails_once_and_redacts_token(new_session, apps, seeded, outbox, simulator, telegram_env):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "CASH")
    simulator.enqueue_responses([QueuedResponse(400, {"ok": False, "description": f"bad bot{telegram_env}"})])

    with new_session() as session:
        outbox.process_outbox_batch(session, max_retries=3, base_backoff=0.01)

    assert len(simulator.requests) == 1
    _, attempts = _event_and_attempts(new_session, order["id"])
    assert [a.estado for a in attempts] == ["FAILED"]
    assert "400" in attempts[0].detalle and "non-retryable" in attempts[0].detalle
    assert telegram_env not in attempts[0].detalle


def test_transfer_alert_has_no_approve_buttons_and_points_to_admin(new_session, apps, seeded, outbox, simulator):
    product, termino = seeded
    transfer = create_web_order(apps["orders"], product, termino, "TRANSFER")

    with new_session() as session:
        outbox.process_outbox_batch(session, base_backoff=0.01)

    (request,) = [r for r in simulator.requests if transfer["id"][:8] in r.body["text"]]
    assert "reply_markup" not in request.body
    assert "Admin API" in request.body["text"]
    assert request.body["chat_id"] == "777000111"


def test_cash_alert_has_approve_and_reject_buttons(new_session, apps, seeded, outbox, simulator):
    product, termino = seeded
    cash = create_web_order(apps["orders"], product, termino, "CASH")

    with new_session() as session:
        outbox.process_outbox_batch(session, base_backoff=0.01)

    buttons = simulator.requests[0].body["reply_markup"]["inline_keyboard"][0]
    assert [b["callback_data"] for b in buttons] == [f"approve:{cash['id']}", f"reject:{cash['id']}"]


def test_events_are_delivered_fifo(new_session, apps, seeded, outbox, simulator):
    product, termino = seeded
    created = [create_web_order(apps["orders"], product, termino, "CASH")["id"] for _ in range(4)]

    with new_session() as session:
        assert outbox.process_outbox_batch(session, base_backoff=0.01) == 4

    sent_prefixes = [r.body["text"].split("#")[1][:8] for r in simulator.requests]
    assert sent_prefixes == [order_id[:8] for order_id in created]


def test_commits_per_event_so_a_crash_never_resends_previous_ones(
    new_session, apps, seeded, outbox, telegram_env, notification_module
):
    product, termino = seeded
    first = create_web_order(apps["orders"], product, termino, "CASH")
    second = create_web_order(apps["orders"], product, termino, "CASH")

    class _FlakyHttp:
        def __init__(self):
            self.calls = 0

        def post(self, url, json):
            self.calls += 1
            if self.calls == 1:
                return httpx.Response(200, json={"ok": True}, request=httpx.Request("POST", url))
            raise RuntimeError("boom inesperado")

    flaky = _FlakyHttp()
    telegram = notification_module("clients.telegram_client")
    sender = telegram.TelegramBotSender(telegram.TelegramConfig.from_env(), http=flaky)
    with new_session() as session:
        outbox.process_outbox_batch(session, sender=sender, base_backoff=0.01)

    _, first_attempts = _event_and_attempts(new_session, first["id"])
    second_event, second_attempts = _event_and_attempts(new_session, second["id"])
    assert [a.estado for a in first_attempts] == ["SENT"]
    assert [a.estado for a in second_attempts] == ["FAILED"]
    assert "boom inesperado" in second_attempts[0].detalle
    assert second_event.procesado_en is not None

    with new_session() as session:
        assert outbox.process_outbox_batch(session, sender=sender) == 0
    assert flaky.calls == 2


def test_missing_config_leaves_events_pending(new_session, apps, seeded, outbox, monkeypatch):
    product, termino = seeded
    order = create_web_order(apps["orders"], product, termino, "CASH")
    monkeypatch.setenv("NOTIFICATION_MODE", "telegram")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)

    with new_session() as session:
        assert outbox.process_outbox_batch(session) == 0

    event, attempts = _event_and_attempts(new_session, order["id"])
    assert event.procesado_en is None and attempts == []


def test_skip_locked_concurrency_prevents_duplicates(new_session, apps, seeded, outbox, simulator):
    product, termino = seeded
    for _ in range(3):
        create_web_order(apps["orders"], product, termino, "CASH")
    simulator.enqueue_responses([QueuedResponse(200, {"ok": True}, delay_seconds=0.15)] * 3)

    def _run_worker(_):
        with new_session() as session:
            return outbox.process_outbox_batch(session, batch_size=1)

    with ThreadPoolExecutor(max_workers=3) as pool:
        counts = list(pool.map(_run_worker, range(3)))

    assert sum(counts) == 3
    assert len(simulator.requests) == 3
    with new_session() as session:
        sent = session.scalars(select(NotificationAttempt).where(NotificationAttempt.estado == "SENT")).all()
    assert len(sent) == 3 and len({a.event_id for a in sent}) == 3


def test_poller_survives_failing_cycles(outbox_poller, monkeypatch):
    calls = []

    def _boom(_session):
        calls.append(1)
        raise RuntimeError("fallo de ciclo")

    monkeypatch.setattr(outbox_poller, "process_outbox_batch", _boom)

    async def _scenario():
        stop = asyncio.Event()
        task = asyncio.create_task(outbox_poller.run_outbox_poller(stop, interval=0.01))
        while len(calls) < 3:
            await asyncio.sleep(0.01)
        stop.set()
        await asyncio.wait_for(task, timeout=1)

    asyncio.run(_scenario())
    assert len(calls) >= 3
