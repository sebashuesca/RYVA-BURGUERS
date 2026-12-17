"""Día 8, Tarea 4: el stream SSE de cocina revalida la sesión y se corta si fue revocada."""

import asyncio
import logging
import threading
import time
import uuid

import pytest
from sqlalchemy import select

from _common.models import Role, User
from tests.support.factories import auth_header, create_user, create_user_and_login

REVOKED = "event: revoked\ndata: {}\n\n"
QUEUE_ROLES = frozenset({"KITCHEN", "CASHIER", "ADMIN"})
NEW_PASSWORD = "nueva-" + uuid.uuid4().hex  # efímera, generada por corrida


class _Authorizer:
    def __init__(self, *answers):
        self._answers = list(answers)
        self.calls = 0

    async def __call__(self) -> bool:
        self.calls += 1
        answer = self._answers[min(self.calls, len(self._answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer


def _never_disconnected():
    async def is_disconnected():
        return False

    return is_disconnected


@pytest.fixture()
def broadcaster_mod(kitchen_module):
    return kitchen_module("services.ticket_broadcaster")


def test_stream_ends_with_revoked_event_when_authorizer_fails(broadcaster_mod):
    async def scenario():
        broadcaster = broadcaster_mod.TicketBroadcaster()
        authorizer = _Authorizer(False)
        stream = broadcaster_mod.sse_events(
            broadcaster, _never_disconnected(), heartbeat_seconds=30.0,
            still_authorized=authorizer, revalidate_seconds=0.01,
        )
        frames = [await stream.__anext__()]
        frames.append(await asyncio.wait_for(stream.__anext__(), timeout=2))
        with pytest.raises(StopAsyncIteration):
            await asyncio.wait_for(stream.__anext__(), timeout=2)
        return frames, authorizer.calls, broadcaster.subscriber_count

    frames, calls, remaining = asyncio.run(scenario())

    assert frames == [": conectado\n\n", REVOKED]
    assert calls == 1
    assert remaining == 0


def test_stream_detects_revocation_while_events_keep_flowing(broadcaster_mod):
    async def scenario():
        broadcaster = broadcaster_mod.TicketBroadcaster()
        broadcaster.bind_loop(asyncio.get_running_loop())
        authorizer = _Authorizer(True, False)
        stream = broadcaster_mod.sse_events(
            broadcaster, _never_disconnected(), heartbeat_seconds=30.0,
            still_authorized=authorizer, revalidate_seconds=0.05,
        )
        frames = [await stream.__anext__()]
        for _ in range(200):
            broadcaster.publish({"order_id": "o-1", "estado": "READY"})
            frame = await asyncio.wait_for(stream.__anext__(), timeout=2)
            frames.append(frame)
            if frame == REVOKED:
                break
            await asyncio.sleep(0.01)
        return frames, authorizer.calls

    frames, calls = asyncio.run(scenario())

    assert frames[-1] == REVOKED
    assert calls == 2
    assert any(f.startswith("event: ticket") for f in frames)


def test_stream_keeps_running_while_authorized(broadcaster_mod):
    async def scenario():
        broadcaster = broadcaster_mod.TicketBroadcaster()
        disconnected = asyncio.Event()

        async def is_disconnected():
            return disconnected.is_set()

        authorizer = _Authorizer(True)
        stream = broadcaster_mod.sse_events(
            broadcaster, is_disconnected, heartbeat_seconds=0.05,
            still_authorized=authorizer, revalidate_seconds=0.01,
        )
        frames = [await stream.__anext__()]
        for _ in range(3):
            frames.append(await asyncio.wait_for(stream.__anext__(), timeout=2))
        disconnected.set()
        with pytest.raises(StopAsyncIteration):
            await asyncio.wait_for(stream.__anext__(), timeout=2)
        return frames, authorizer.calls, broadcaster.subscriber_count

    frames, calls, remaining = asyncio.run(scenario())

    assert frames == [": conectado\n\n"] + [": ping\n\n"] * 3
    assert calls >= 2
    assert remaining == 0


def test_stream_survives_authorizer_errors(broadcaster_mod, caplog):
    async def scenario():
        broadcaster = broadcaster_mod.TicketBroadcaster()
        authorizer = _Authorizer(RuntimeError("BD caída"), True)
        stream = broadcaster_mod.sse_events(
            broadcaster, _never_disconnected(), heartbeat_seconds=0.05,
            still_authorized=authorizer, revalidate_seconds=0.01,
        )
        frames = [await stream.__anext__()]
        for _ in range(2):
            frames.append(await asyncio.wait_for(stream.__anext__(), timeout=2))
        await stream.aclose()
        return frames, authorizer.calls

    with caplog.at_level(logging.WARNING, logger="ryva.kitchen.broadcaster"):
        frames, calls = asyncio.run(scenario())

    assert REVOKED not in frames
    assert calls >= 2
    assert any("revalidar" in r.getMessage() for r in caplog.records)


@pytest.fixture()
def authorizer_mod(kitchen_module):
    return kitchen_module("services.stream_authorizer")


def _authorized(authorizer_mod, token, roles=QUEUE_ROLES) -> bool:
    return asyncio.run(authorizer_mod.make_stream_authorizer(token, roles)())


def test_authorizer_true_for_valid_session(db_session, apps, seeded, authorizer_mod):
    _, token = create_user_and_login(db_session, apps["identity"], "KITCHEN")

    assert _authorized(authorizer_mod, token) is True
    assert _authorized(authorizer_mod, "no-es-un-jwt") is False


def test_authorizer_false_after_password_change(db_session, apps, seeded, authorizer_mod):
    user, password = create_user(db_session, "KITCHEN")
    token = apps["identity"].post("/login", json={"correo": user.correo, "password": password}).json()["access_token"]
    assert _authorized(authorizer_mod, token) is True

    changed = apps["identity"].post(
        "/password/change",
        json={"current_password": password, "new_password": NEW_PASSWORD},
        headers=auth_header(token),
    )

    assert changed.status_code == 200, changed.text
    assert _authorized(authorizer_mod, token) is False
    assert _authorized(authorizer_mod, changed.json()["access_token"]) is True


def test_authorizer_false_after_role_change(db_session, new_session, apps, seeded, authorizer_mod):
    user, token = create_user_and_login(db_session, apps["identity"], "KITCHEN")
    kitchen_only = frozenset({"KITCHEN"})
    assert _authorized(authorizer_mod, token, kitchen_only) is True

    # Cambio directo en BD (sin subir token_version): el authorizer debe revisar el rol en sí.
    with new_session() as session:
        stored = session.get(User, user.id)
        stored.role_id = session.scalar(select(Role).where(Role.nombre == "CASHIER")).id
        session.commit()

    assert _authorized(authorizer_mod, token, kitchen_only) is False


@pytest.mark.parametrize("field, value", [("activo", False), ("must_change_password", True)])
def test_authorizer_false_when_user_blocked(db_session, new_session, apps, seeded, authorizer_mod, field, value):
    user, token = create_user_and_login(db_session, apps["identity"], "KITCHEN")
    with new_session() as session:
        setattr(session.get(User, user.id), field, value)
        session.commit()

    assert _authorized(authorizer_mod, token) is False


STREAM_DEADLINE_SECONDS = 5.0
DEADLINE_MARKER = ": plazo-de-prueba-vencido\n\n"


def _bounded_sse_events(real_sse_events, deadline_seconds: float):
    """
    El TestClient de Starlette bufferiza la respuesta completa: un stream infinito colgaría la prueba.
    Este envoltorio (heartbeat corto = control cada 0.2 s) corta el stream al vencer el plazo.
    """

    async def _events(*args, **kwargs):
        deadline = time.monotonic() + deadline_seconds
        inner = real_sse_events(*args, heartbeat_seconds=0.2, **kwargs)
        try:
            async for frame in inner:
                yield frame
                if time.monotonic() > deadline:
                    yield DEADLINE_MARKER
                    return
        finally:
            await inner.aclose()

    return _events


def test_http_stream_closes_with_revoked_event_when_user_deactivated(
    db_session, new_session, apps, seeded, monkeypatch, kitchen_module, broadcaster_mod
):
    user, token = create_user_and_login(db_session, apps["identity"], "KITCHEN")
    monkeypatch.setenv("KDS_STREAM_REVALIDATE_SECONDS", "0.1")
    bounded = _bounded_sse_events(broadcaster_mod.sse_events, STREAM_DEADLINE_SECONDS)
    monkeypatch.setattr(kitchen_module("routers.stream"), "sse_events", bounded)

    def _deactivate():
        with new_session() as session:
            session.get(User, user.id).activo = False
            session.commit()

    timer = threading.Timer(0.3, _deactivate)
    with apps["kitchen"] as client:
        timer.start()
        with client.stream("GET", "/stream", headers=auth_header(token)) as resp:
            assert resp.status_code == 200
            body = "".join(resp.iter_text())
    timer.join(STREAM_DEADLINE_SECONDS)

    assert DEADLINE_MARKER not in body, f"el stream no se cerró en {STREAM_DEADLINE_SECONDS}s tras desactivar al usuario"
    assert body.startswith(": conectado\n\n")
    assert body.endswith(REVOKED)


@pytest.mark.parametrize("raw, expected", [(None, 60.0), ("5", 5.0), ("abc", 60.0), ("0", 60.0), ("-3", 60.0)])
def test_revalidate_seconds_from_env(kitchen_module, monkeypatch, raw, expected):
    stream_router = kitchen_module("routers.stream")
    if raw is None:
        monkeypatch.delenv("KDS_STREAM_REVALIDATE_SECONDS", raising=False)
    else:
        monkeypatch.setenv("KDS_STREAM_REVALIDATE_SECONDS", raw)

    assert stream_router.stream_revalidate_seconds() == expected
