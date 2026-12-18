"""Día 9, Tarea 4: la revalidación del stream KDS tiene timeout y no acumula hilos."""

import asyncio
import threading

import pytest

REVOKED = "event: revoked\ndata: {}\n\n"
CONNECTED = ": conectado\n\n"
PING = ": ping\n\n"


class _Authorizer:
    """Responde en orden; repite la última respuesta. `"hang"` = no termina nunca."""

    def __init__(self, *answers):
        self._answers = list(answers)
        self.calls = 0

    async def __call__(self) -> bool:
        self.calls += 1
        answer = self._answers[min(self.calls, len(self._answers)) - 1]
        if answer == "hang":
            await asyncio.Event().wait()
        if isinstance(answer, Exception):
            raise answer
        return answer


async def _never_disconnected() -> bool:
    return False


@pytest.fixture()
def broadcaster_mod(kitchen_module):
    return kitchen_module("services.ticket_broadcaster")


@pytest.fixture()
def authorizer_mod(kitchen_module):
    return kitchen_module("services.stream_authorizer")


def test_hung_authorizer_does_not_block_pings(broadcaster_mod):
    async def scenario():
        broadcaster = broadcaster_mod.TicketBroadcaster()
        stream = broadcaster_mod.sse_events(
            broadcaster, _never_disconnected, heartbeat_seconds=0.05,
            still_authorized=_Authorizer("hang"), revalidate_seconds=0.01,
            revalidate_timeout=0.02, max_failed_checks=100,
        )
        frames = [await stream.__anext__()]
        for _ in range(2):
            frames.append(await asyncio.wait_for(stream.__anext__(), timeout=2))
        await stream.aclose()
        return frames

    assert asyncio.run(scenario()) == [CONNECTED, PING, PING]


def test_three_consecutive_failed_checks_end_the_stream_without_revoked(broadcaster_mod):
    async def scenario():
        broadcaster = broadcaster_mod.TicketBroadcaster()
        authorizer = _Authorizer(RuntimeError("BD caída"))
        stream = broadcaster_mod.sse_events(
            broadcaster, _never_disconnected, heartbeat_seconds=30.0,
            still_authorized=authorizer, revalidate_seconds=0.01, revalidate_timeout=0.02,
        )
        frames = [frame async for frame in _bounded(stream, 2)]
        return frames, authorizer.calls, broadcaster.subscriber_count

    frames, calls, remaining = asyncio.run(scenario())

    assert frames == [CONNECTED]
    assert calls == 3
    assert remaining == 0


def test_a_successful_check_resets_the_failure_count(broadcaster_mod):
    async def scenario():
        broadcaster = broadcaster_mod.TicketBroadcaster()
        error = RuntimeError("BD caída")
        authorizer = _Authorizer(error, error, True, error, error, error)
        stream = broadcaster_mod.sse_events(
            broadcaster, _never_disconnected, heartbeat_seconds=30.0,
            still_authorized=authorizer, revalidate_seconds=0.01, revalidate_timeout=0.02,
        )
        frames = [frame async for frame in _bounded(stream, 2)]
        return frames, authorizer.calls

    frames, calls = asyncio.run(scenario())

    assert REVOKED not in frames
    assert calls == 6


def test_disconnect_ends_the_stream_while_a_check_hangs(broadcaster_mod):
    async def scenario():
        broadcaster = broadcaster_mod.TicketBroadcaster()
        disconnected = asyncio.Event()

        async def is_disconnected():
            return disconnected.is_set()

        stream = broadcaster_mod.sse_events(
            broadcaster, is_disconnected, heartbeat_seconds=30.0,
            still_authorized=_Authorizer("hang"), revalidate_seconds=0.01,
            revalidate_timeout=0.05, max_failed_checks=100,
        )
        first = await stream.__anext__()
        disconnected.set()
        with pytest.raises(StopAsyncIteration):
            await asyncio.wait_for(stream.__anext__(), timeout=2)
        return first, broadcaster.subscriber_count

    first, remaining = asyncio.run(scenario())

    assert first == CONNECTED
    assert remaining == 0


def test_authorizer_does_not_start_a_second_thread_while_one_is_in_flight(authorizer_mod, monkeypatch):
    release = threading.Event()
    calls = []

    def blocked(raw_token, allowed_roles):
        calls.append(raw_token)
        release.wait(5)
        return True

    monkeypatch.setattr(authorizer_mod, "_session_still_valid", blocked)

    async def scenario():
        authorizer = authorizer_mod.make_stream_authorizer("tok", frozenset({"KITCHEN"}))
        outcomes = []
        for _ in range(2):
            try:
                outcomes.append(await asyncio.wait_for(authorizer(), timeout=0.05))
            except (asyncio.TimeoutError, TimeoutError):
                outcomes.append("timeout")
        release.set()
        await asyncio.sleep(0.05)  # el hilo colgado termina
        outcomes.append(await asyncio.wait_for(authorizer(), timeout=2))
        return outcomes

    outcomes = asyncio.run(scenario())

    assert outcomes == ["timeout", "timeout", True]
    assert len(calls) == 2  # el primero (colgado) y el último; nunca dos a la vez


@pytest.mark.parametrize("raw, expected", [(None, 5.0), ("2.5", 2.5), ("abc", 5.0), ("0", 5.0), ("-1", 5.0)])
def test_revalidate_timeout_seconds_from_env(kitchen_module, monkeypatch, raw, expected):
    stream_router = kitchen_module("routers.stream")
    if raw is None:
        monkeypatch.delenv("KDS_STREAM_REVALIDATE_TIMEOUT_SECONDS", raising=False)
    else:
        monkeypatch.setenv("KDS_STREAM_REVALIDATE_TIMEOUT_SECONDS", raw)

    assert stream_router.stream_revalidate_timeout_seconds() == expected


async def _bounded(stream, seconds: float):
    """Itera el stream hasta que termine; falla si no termina en `seconds`."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + seconds
    while True:
        try:
            yield await asyncio.wait_for(stream.__anext__(), timeout=max(0.0, deadline - loop.time()))
        except StopAsyncIteration:
            return
