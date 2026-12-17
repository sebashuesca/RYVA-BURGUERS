"""Día 7, Tarea 4: límite de intentos de login contra el Redis real de pruebas."""

import uuid

import pytest

from _common.messaging.redis_client import get_redis_client
from tests.support.factories import auth_header, create_user, create_user_and_login

ATTEMPT_PREFIX = "ryva:login:fail:"


@pytest.fixture(autouse=True)
def clean_attempts():
    client = get_redis_client()
    try:
        for key in client.scan_iter(match=ATTEMPT_PREFIX + "*"):
            client.delete(key)
        yield
        for key in client.scan_iter(match=ATTEMPT_PREFIX + "*"):
            client.delete(key)
    finally:
        client.close()


def _login(apps, correo: str, password: str, ip: str = "203.0.113.10"):
    return apps["identity"].post("/login", json={"correo": correo, "password": password}, headers={"X-Real-IP": ip})


def test_http_429_has_retry_after_and_code(db_session, apps, seeded):
    user, password = create_user(db_session, "CASHIER")

    for _ in range(5):
        assert _login(apps, user.correo, "incorrecta-" + password).status_code == 401
    blocked = _login(apps, user.correo, password)

    assert blocked.status_code == 429
    assert blocked.json()["code"] == "too_many_attempts"
    assert blocked.headers["Retry-After"] == "900"
    client = get_redis_client()
    try:
        keys = list(client.scan_iter(match=ATTEMPT_PREFIX + "*"))
        assert keys and all(user.correo not in key for key in keys)
        assert 0 < client.ttl(keys[0]) <= 900
    finally:
        client.close()


def test_different_ip_not_blocked(db_session, apps, seeded):
    user, password = create_user(db_session, "CASHIER")

    for _ in range(5):
        _login(apps, user.correo, "incorrecta-" + password, ip="203.0.113.10")

    assert _login(apps, user.correo, password, ip="203.0.113.10").status_code == 429
    assert _login(apps, user.correo, password, ip="198.51.100.20").status_code == 200


def test_password_change_wrong_current_is_throttled(db_session, apps, seeded):
    user, token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    body = {"current_password": "incorrecta-" + uuid.uuid4().hex, "new_password": "nueva-" + uuid.uuid4().hex}

    for _ in range(5):
        resp = apps["identity"].post("/password/change", json=body, headers=auth_header(token))
        assert resp.status_code == 401
    blocked = apps["identity"].post("/password/change", json=body, headers=auth_header(token))

    assert blocked.status_code == 429
    assert blocked.json()["code"] == "too_many_attempts"
