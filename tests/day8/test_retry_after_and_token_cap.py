"""Día 8, Tarea 3: `Retry-After` con el TTL real y tope de longitud de `X-Order-Token`."""

import pytest

from _common.domain.errors import TooManyAttempts
from _common.messaging.redis_client import get_redis_client
from tests.support.factories import create_user, create_web_order
from tests.support.redis_helpers import force_attempt_ttl

ATTEMPT_PREFIX = "ryva:login:fail:"
WINDOW_SECONDS = 900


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


def _login(apps, correo: str, password: str):
    return apps["identity"].post("/login", json={"correo": correo, "password": password})


def test_retry_after_reflects_remaining_ttl(db_session, apps, seeded):
    user, password = create_user(db_session, "CASHIER")
    for _ in range(5):
        assert _login(apps, user.correo, "incorrecta-" + password).status_code == 401
    client = get_redis_client()
    try:
        assert force_attempt_ttl(client, 120) >= 1
    finally:
        client.close()

    blocked = _login(apps, user.correo, password)

    assert blocked.status_code == 429
    assert 1 <= int(blocked.headers["Retry-After"]) <= 120


class _StoreWithTtl:
    def __init__(self, ttl) -> None:
        self._ttl = ttl

    def register_attempt(self, key: str, window_seconds: int) -> int:
        return 99

    def ttl_seconds(self, key: str):
        if isinstance(self._ttl, Exception):
            raise self._ttl
        return self._ttl

    def reset(self, key: str) -> None:
        return None


@pytest.mark.parametrize("ttl", [None, ConnectionError("redis down")])
def test_retry_after_defaults_when_ttl_unknown(identity_module, ttl):
    throttle = identity_module("services.login_throttle").LoginThrottle(_StoreWithTtl(ttl))

    with pytest.raises(TooManyAttempts) as caught:
        throttle.reserve("clave")

    assert caught.value.retry_after == WINDOW_SECONDS


def test_retry_after_is_at_least_one_second(identity_module):
    throttle = identity_module("services.login_throttle").LoginThrottle(_StoreWithTtl(0))

    with pytest.raises(TooManyAttempts) as caught:
        throttle.reserve("clave")

    assert caught.value.retry_after == 1


@pytest.fixture()
def web_order(apps, seeded):
    product, termino = seeded
    return create_web_order(apps["orders"], product, termino, "TRANSFER")


def test_oversized_order_token_is_404(apps, web_order):
    url = f"/orders/{web_order['id']}"

    oversized = apps["orders"].get(url, headers={"X-Order-Token": "a" * 129})
    declare = apps["orders"].post(f"{url}/payment/declare", headers={"X-Order-Token": "a" * 4096})

    assert oversized.status_code == 404 and oversized.json()["code"] == "not_found"
    assert declare.status_code == 404 and declare.json()["code"] == "not_found"


def test_token_within_cap_still_works(apps, web_order):
    resp = apps["orders"].get(f"/orders/{web_order['id']}", headers={"X-Order-Token": web_order["tracking_token"]})

    assert resp.status_code == 200
    assert len(web_order["tracking_token"]) <= 128
