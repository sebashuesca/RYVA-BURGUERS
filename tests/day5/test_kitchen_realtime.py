"""Tarea 3 (Día 5): suscriptor Redis del KDS (backoff, logs limpios) y stream SSE."""

import asyncio
import json
import logging
import threading
import time

import pytest
import redis

from _common.messaging.kitchen_publisher import KITCHEN_CHANNEL, get_redis_client

SUBSCRIBER_LOGGER = "ryva.kitchen.subscriber"


class _Sink:
    def __init__(self) -> None:
        self.events: list[dict] = []
        self._lock = threading.Lock()

    def publish(self, event: dict) -> None:
        with self._lock:
            self.events.append(event)

    def ids(self) -> list[str]:
        with self._lock:
            return [e["order_id"] for e in self.events]


class _FakePubSub:
    def __init__(self, on_get):
        self._on_get = on_get

    def subscribe(self, *_channels):
        return None

    def get_message(self, timeout=None):
        return self._on_get()

    def close(self):
        return None


class _FakeClient:
    def __init__(self, on_get):
        self._on_get = on_get

    def pubsub(self, **_kwargs):
        return _FakePubSub(self._on_get)

    def close(self):
        return None


@pytest.fixture()
def subscriber(kitchen_module):
    return kitchen_module("workers.kitchen_subscriber")


def _wait_until(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_subscriber_forwards_events_and_discards_invalid_json(subscriber, caplog):
    sink, stop = _Sink(), threading.Event()
    thread = threading.Thread(target=subscriber.run_kitchen_subscriber, args=(stop, sink), daemon=True)
    publisher = get_redis_client()
    with caplog.at_level(logging.INFO, logger=SUBSCRIBER_LOGGER):
        thread.start()
        try:
            assert _wait_until(lambda: (publisher.publish(KITCHEN_CHANNEL, json.dumps({"order_id": "probe"})), "probe" in sink.ids())[1])
            publisher.publish(KITCHEN_CHANNEL, "esto-no-es-json")
            publisher.publish(KITCHEN_CHANNEL, json.dumps({"estado": "ACCEPTED"}))
            publisher.publish(KITCHEN_CHANNEL, json.dumps({"order_id": "real-1", "estado": "ACCEPTED"}))
            assert _wait_until(lambda: "real-1" in sink.ids())
        finally:
            stop.set()
            thread.join(5)
            publisher.close()

    assert not thread.is_alive()
    assert set(sink.ids()) == {"probe", "real-1"}
    messages = [r.getMessage() for r in caplog.records if r.name == SUBSCRIBER_LOGGER]
    assert any(m.startswith("Suscrito al canal") for m in messages)
    assert any("JSON inválido" in m for m in messages)
    assert any("sin order_id" in m for m in messages)


def test_redis_outage_uses_capped_exponential_backoff_with_clean_logs(subscriber, caplog):
    stop, delays = threading.Event(), []

    def _down():
        raise redis.ConnectionError("Error 111 connecting to redis:6379. Connection refused.")

    def _wait(delay):
        delays.append(delay)
        if len(delays) == 7:
            stop.set()

    with caplog.at_level(logging.INFO, logger=SUBSCRIBER_LOGGER):
        subscriber.run_kitchen_subscriber(stop, _Sink(), _down, base_backoff=0.5, max_backoff=10.0, wait_fn=_wait)

    assert delays == [0.5, 1.0, 2.0, 4.0, 8.0, 10.0, 10.0]
    warnings = [r for r in caplog.records if r.name == SUBSCRIBER_LOGGER and r.levelno == logging.WARNING]
    assert len(warnings) == 7
    assert all(r.exc_info is None for r in warnings), "una caída de Redis no debe volcar traceback"
    assert warnings[0].getMessage() == "Redis no disponible (ConnectionError); reintento en 0.5s"


def test_backoff_resets_after_a_successful_reconnection(subscriber, caplog):
    stop, delays, calls = threading.Event(), [], {"n": 0}

    def _drop():
        raise redis.ConnectionError("conexión perdida")

    def _stop_after_first_poll():
        stop.set()
        return None

    def _factory():
        calls["n"] += 1
        if calls["n"] <= 2:
            raise redis.ConnectionError("caído")
        return _FakeClient(_drop if calls["n"] == 3 else _stop_after_first_poll)

    with caplog.at_level(logging.INFO, logger=SUBSCRIBER_LOGGER):
        subscriber.run_kitchen_subscriber(stop, _Sink(), _factory, base_backoff=0.5, max_backoff=10.0, wait_fn=delays.append)

    assert delays == [0.5, 1.0, 0.5]
    infos = [r.getMessage() for r in caplog.records if r.name == SUBSCRIBER_LOGGER and r.levelno == logging.INFO]
    assert infos[0].startswith("Suscrito al canal") and infos[1].startswith("Reconectado al canal")


def test_unexpected_errors_are_logged_with_traceback_and_retried(subscriber, caplog):
    stop, delays = threading.Event(), []

    def _boom():
        raise RuntimeError("bug inesperado")

    def _wait(delay):
        delays.append(delay)
        stop.set()

    with caplog.at_level(logging.INFO, logger=SUBSCRIBER_LOGGER):
        subscriber.run_kitchen_subscriber(stop, _Sink(), _boom, wait_fn=_wait)

    (error,) = [r for r in caplog.records if r.name == SUBSCRIBER_LOGGER and r.levelno == logging.ERROR]
    assert error.exc_info is not None and delays == [0.5]


def test_sse_stream_delivers_events_published_from_another_thread(kitchen_module):
    broadcaster_mod = kitchen_module("services.ticket_broadcaster")

    async def scenario():
        broadcaster = broadcaster_mod.TicketBroadcaster()
        broadcaster.bind_loop(asyncio.get_running_loop())
        disconnected = asyncio.Event()

        async def is_disconnected():
            return disconnected.is_set()

        stream = broadcaster_mod.sse_events(broadcaster, is_disconnected, heartbeat_seconds=0.2)
        frames = [await stream.__anext__()]
        assert broadcaster.subscriber_count == 1
        threading.Thread(target=broadcaster.publish, args=({"order_id": "o-1", "estado": "READY"},)).start()
        frames.append(await asyncio.wait_for(stream.__anext__(), timeout=2))
        frames.append(await asyncio.wait_for(stream.__anext__(), timeout=2))  # silencio -> heartbeat
        disconnected.set()
        with pytest.raises(StopAsyncIteration):
            await asyncio.wait_for(stream.__anext__(), timeout=2)
        return frames, broadcaster.subscriber_count

    frames, remaining = asyncio.run(scenario())

    assert frames == [": conectado\n\n", 'event: ticket\ndata: {"order_id": "o-1", "estado": "READY"}\n\n', ": ping\n\n"]
    assert remaining == 0


def test_stream_requires_staff_authentication(apps):
    assert apps["kitchen"].get("/stream").status_code == 401
