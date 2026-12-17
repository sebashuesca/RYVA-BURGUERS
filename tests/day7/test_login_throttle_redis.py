"""Día 7, Tarea 4: límite de intentos de login contra el Redis real de pruebas."""

import uuid

import pytest
from fastapi.testclient import TestClient

from _common.messaging.redis_client import get_redis_client
from tests.support.factories import auth_header, create_user, create_user_and_login

ATTEMPT_PREFIX = "ryva:login:fail:"


@pytest.fixture(autouse=True)
def clean_attempts():
    """Borra solo contadores de intentos, y en la base lógica de pruebas (REDIS_DB=1), no la de desarrollo."""
    client = get_redis_client()
    try:
        for key in client.scan_iter(match=ATTEMPT_PREFIX + "*"):
            client.delete(key)
        yield
        for key in client.scan_iter(match=ATTEMPT_PREFIX + "*"):
            client.delete(key)
    finally:
        client.close()


class _FromPeer:
    """Envoltorio ASGI que fija la IP del par TCP (esta versión de TestClient no acepta `client=`)."""

    def __init__(self, app, host: str) -> None:
        self._app = app
        self._client = (host, 50000)

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            scope = {**scope, "client": self._client}
        await self._app(scope, receive, send)


def _client_from(apps, host: str) -> TestClient:
    return TestClient(_FromPeer(apps["identity"].app, host))


@pytest.fixture()
def via_proxy(apps, monkeypatch):
    """Cliente cuya conexión llega desde la red del gateway (proxy de confianza)."""
    monkeypatch.setenv("TRUSTED_PROXY_CIDRS", "10.0.0.0/8")
    return _client_from(apps, "10.1.2.3")


def _login(client, correo: str, password: str, ip: str = "203.0.113.10"):
    return client.post("/login", json={"correo": correo, "password": password}, headers={"X-Real-IP": ip})


def test_http_429_has_retry_after_and_code(db_session, via_proxy, seeded):
    user, password = create_user(db_session, "CASHIER")

    for _ in range(5):
        assert _login(via_proxy, user.correo, "incorrecta-" + password).status_code == 401
    blocked = _login(via_proxy, user.correo, password)

    assert blocked.status_code == 429
    assert blocked.json()["code"] == "too_many_attempts"
    assert 1 <= int(blocked.headers["Retry-After"]) <= 900
    client = get_redis_client()
    try:
        keys = list(client.scan_iter(match=ATTEMPT_PREFIX + "*"))
        assert keys and all(user.correo not in key for key in keys)
        assert 0 < client.ttl(keys[0]) <= 900
    finally:
        client.close()


def test_different_ip_not_blocked(db_session, via_proxy, seeded):
    user, password = create_user(db_session, "CASHIER")

    for _ in range(5):
        _login(via_proxy, user.correo, "incorrecta-" + password, ip="203.0.113.10")

    assert _login(via_proxy, user.correo, password, ip="203.0.113.10").status_code == 429
    assert _login(via_proxy, user.correo, password, ip="198.51.100.20").status_code == 200


def test_spoofed_real_ip_from_untrusted_peer_is_ignored(db_session, apps, seeded, monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXY_CIDRS", "10.0.0.0/8")
    direct = _client_from(apps, "203.0.113.99")
    user, password = create_user(db_session, "CASHIER")

    for i in range(5):  # cada intento finge una IP distinta: no debe abrir contadores nuevos
        assert _login(direct, user.correo, "incorrecta-" + password, ip=f"198.51.100.{i}").status_code == 401

    blocked = _login(direct, user.correo, password, ip="198.51.100.200")
    assert blocked.status_code == 429


def test_test_runner_uses_isolated_redis_db():
    client = get_redis_client()
    try:
        assert client.connection_pool.connection_kwargs["db"] == 1
        assert client.ping()
    finally:
        client.close()


@pytest.mark.parametrize(("raw", "expected"), [(None, 0), ("3", 3)])
def test_redis_db_comes_from_env(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv("REDIS_DB", raising=False)
    else:
        monkeypatch.setenv("REDIS_DB", raw)
    client = get_redis_client()
    try:
        assert client.connection_pool.connection_kwargs["db"] == expected
    finally:
        client.close()


def test_register_attempt_counts_and_always_sets_expiry(identity_module):
    store_mod = identity_module("repositories.redis_attempt_store")
    client = get_redis_client()
    try:
        store = store_mod.RedisAttemptStore(client)
        assert [store.register_attempt("clave-prueba", 900) for _ in range(3)] == [1, 2, 3]
        assert 0 < client.ttl(ATTEMPT_PREFIX + "clave-prueba") <= 900
        store.reset("clave-prueba")
        assert client.exists(ATTEMPT_PREFIX + "clave-prueba") == 0
    finally:
        client.close()


def test_password_change_wrong_current_is_throttled(db_session, apps, seeded):
    user, token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    body = {"current_password": "incorrecta-" + uuid.uuid4().hex, "new_password": "nueva-" + uuid.uuid4().hex}

    for _ in range(5):
        resp = apps["identity"].post("/password/change", json=body, headers=auth_header(token))
        assert resp.status_code == 401
    blocked = apps["identity"].post("/password/change", json=body, headers=auth_header(token))

    assert blocked.status_code == 429
    assert blocked.json()["code"] == "too_many_attempts"
