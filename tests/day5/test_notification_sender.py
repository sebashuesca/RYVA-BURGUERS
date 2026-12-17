"""Tarea 1 (Día 5): puerto NotificationSender con adaptadores Telegram real / simulado."""

import logging
import secrets
import uuid

import httpx
import pytest
from sqlalchemy import select

from _common.models import NotificationAttempt, OutboxEvent
from tests.support.factories import create_web_order
from tests.support.telegram_simulator import TelegramBotSimulator


@pytest.fixture()
def sender_factory(notification_module):
    return notification_module("clients.sender_factory")


@pytest.fixture()
def clear_notification_env(monkeypatch):
    for var in ("NOTIFICATION_MODE", "TELEGRAM_BOT_TOKEN", "TELEGRAM_ADMIN_CHAT_ID"):
        monkeypatch.delenv(var, raising=False)
    return monkeypatch


@pytest.mark.parametrize(
    "mode, with_token, expected",
    [
        ("simulator", False, "SimulatedSender"),
        ("SIMULATOR", False, "SimulatedSender"),
        ("telegram", True, "TelegramBotSender"),
        ("telegram", False, None),
        (None, True, "TelegramBotSender"),
        (None, False, None),
    ],
)
def test_factory_selects_adapter_by_mode(sender_factory, clear_notification_env, mode, with_token, expected):
    if mode is not None:
        clear_notification_env.setenv("NOTIFICATION_MODE", mode)
    if with_token:
        clear_notification_env.setenv("TELEGRAM_BOT_TOKEN", f"tok-{secrets.token_urlsafe(8)}")
        clear_notification_env.setenv("TELEGRAM_ADMIN_CHAT_ID", "777000111")

    sender = sender_factory.build_sender_from_env()
    try:
        assert (type(sender).__name__ if sender else None) == expected
    finally:
        if sender is not None:
            sender.close()


def test_unknown_mode_pauses_with_warning(sender_factory, clear_notification_env, caplog):
    clear_notification_env.setenv("NOTIFICATION_MODE", "carrier-pigeon")
    clear_notification_env.setenv("TELEGRAM_BOT_TOKEN", "tok-irrelevante")
    clear_notification_env.setenv("TELEGRAM_ADMIN_CHAT_ID", "777000111")

    with caplog.at_level(logging.WARNING):
        assert sender_factory.build_sender_from_env() is None
    assert any("carrier-pigeon" in rec.getMessage() for rec in caplog.records)


@pytest.fixture()
def no_http(monkeypatch):
    """
    Cualquier intento de abrir o usar el transporte de red real de httpx falla la prueba.
    (El TestClient de Starlette hereda de httpx.Client pero usa su propio transporte en memoria.)
    """

    def _forbidden(*_args, **_kwargs):
        raise AssertionError("El modo simulador no debe hacer llamadas HTTP")

    monkeypatch.setattr(httpx.HTTPTransport, "__init__", _forbidden)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _forbidden)


def test_simulator_drains_outbox_fifo_without_http_or_false_failures(
    new_session, apps, seeded, outbox, clear_notification_env, no_http, caplog
):
    product, termino = seeded
    clear_notification_env.setenv("NOTIFICATION_MODE", "simulator")
    created = [create_web_order(apps["orders"], product, termino, method)["id"] for method in ("CASH", "TRANSFER", "LOCAL_CARD")]

    with caplog.at_level(logging.INFO):
        with new_session() as session:
            assert outbox.process_outbox_batch(session) == 3

    with new_session() as session:
        events = session.scalars(select(OutboxEvent).order_by(OutboxEvent.creado_en.asc())).all()
        attempts = session.scalars(select(NotificationAttempt).order_by(NotificationAttempt.fecha.asc())).all()

    assert [str(e.order_id) for e in events] == created
    assert all(e.procesado_en is not None for e in events)
    assert [a.event_id for a in attempts] == [e.id for e in events]  # FIFO
    assert {a.estado for a in attempts} == {"SENT"}
    assert {a.canal for a in attempts} == {"TELEGRAM_SIMULATED"}
    assert all("SIMULATED" in a.detalle for a in attempts)

    simulated_logs = [rec.getMessage() for rec in caplog.records if "SIMULATED" in rec.getMessage()]
    for order_id in created:
        assert any(f"#{order_id[:8]}" in line for line in simulated_logs)


def test_simulator_mode_does_not_need_token(new_session, apps, seeded, outbox, clear_notification_env, no_http):
    product, termino = seeded
    clear_notification_env.setenv("NOTIFICATION_MODE", "simulator")
    create_web_order(apps["orders"], product, termino, "CASH")

    with new_session() as session:
        assert outbox.process_outbox_batch(session) == 1


def test_real_mode_still_calls_telegram_api(new_session, apps, seeded, outbox, clear_notification_env):
    product, termino = seeded
    token = f"sim-{secrets.token_urlsafe(12)}"
    clear_notification_env.setenv("NOTIFICATION_MODE", "telegram")
    clear_notification_env.setenv("TELEGRAM_BOT_TOKEN", token)
    clear_notification_env.setenv("TELEGRAM_ADMIN_CHAT_ID", "777000111")
    order = create_web_order(apps["orders"], product, termino, "CASH")

    with TelegramBotSimulator(expected_bot_token=token) as sim:
        clear_notification_env.setenv("TELEGRAM_API_BASE_URL", sim.base_url)
        with new_session() as session:
            assert outbox.process_outbox_batch(session) == 1
        assert len(sim.requests) == 1

    with new_session() as session:
        event = session.scalar(select(OutboxEvent).where(OutboxEvent.order_id == uuid.UUID(order["id"])))
        (attempt,) = session.scalars(select(NotificationAttempt).where(NotificationAttempt.event_id == event.id)).all()
    assert (attempt.estado, attempt.canal) == ("SENT", "TELEGRAM")
    assert token not in attempt.detalle


def test_processor_accepts_injected_sender(new_session, apps, seeded, outbox, notification_module, no_http):
    """El procesador depende del puerto: cualquier adaptador inyectado sirve (DI explícita)."""
    product, termino = seeded
    create_web_order(apps["orders"], product, termino, "CASH")
    port = notification_module("clients.notification_sender")

    class _Recorder:
        channel = "TEST_DOUBLE"

        def __init__(self):
            self.texts: list[str] = []

        def send(self, text, reply_markup):
            self.texts.append(text)
            return port.SendResult(sent=True, retryable=False, detail="ok de prueba")

        def redact(self, text):
            return text

        def close(self):
            pass

    recorder = _Recorder()
    with new_session() as session:
        assert outbox.process_outbox_batch(session, sender=recorder) == 1
    assert len(recorder.texts) == 1
