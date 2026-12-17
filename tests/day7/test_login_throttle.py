"""Día 7, Tarea 4: límite de intentos de login (unidad, con store en memoria)."""

import hashlib
import logging

import pytest

from tests.support.factories import create_user

WINDOW_SECONDS = 900


class FakeAttemptStore:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def failures(self, key: str) -> int:
        return self.counts.get(key, 0)

    def record_failure(self, key: str, window_seconds: int) -> None:
        self.counts[key] = self.counts.get(key, 0) + 1

    def reset(self, key: str) -> None:
        self.counts.pop(key, None)


class BrokenAttemptStore:
    def failures(self, key: str) -> int:
        raise ConnectionError("redis down")

    def record_failure(self, key: str, window_seconds: int) -> None:
        raise ConnectionError("redis down")

    def reset(self, key: str) -> None:
        raise ConnectionError("redis down")


@pytest.fixture()
def throttle_mod(identity_module):
    return identity_module("services.login_throttle")


@pytest.fixture()
def use_store(apps, identity_module, throttle_mod):
    """Sustituye el store del throttle del servicio identity por uno controlado por la prueba."""
    get_login_throttle = identity_module("dependencies.throttle").get_login_throttle
    identity_app = apps["identity"].app

    def _install(store):
        identity_app.dependency_overrides[get_login_throttle] = lambda: throttle_mod.LoginThrottle(store)
        return store

    yield _install
    identity_app.dependency_overrides.pop(get_login_throttle, None)


def _login(apps, correo: str, password: str):
    return apps["identity"].post("/login", json={"correo": correo, "password": password})


def test_fifth_failure_then_blocks(db_session, apps, seeded, use_store):
    use_store(FakeAttemptStore())
    user, password = create_user(db_session, "CASHIER")

    for _ in range(5):
        assert _login(apps, user.correo, "incorrecta-" + password).status_code == 401

    blocked = _login(apps, user.correo, password)
    assert blocked.status_code == 429
    assert blocked.json() == {"detail": "Demasiados intentos. Intenta más tarde", "code": "too_many_attempts"}
    assert blocked.headers["Retry-After"] == str(WINDOW_SECONDS)


def test_success_resets_counter(db_session, apps, seeded, use_store):
    store = use_store(FakeAttemptStore())
    user, password = create_user(db_session, "CASHIER")

    for _ in range(4):
        assert _login(apps, user.correo, "incorrecta-" + password).status_code == 401
    assert _login(apps, user.correo, password).status_code == 200
    assert store.counts == {}

    for _ in range(4):
        assert _login(apps, user.correo, "incorrecta-" + password).status_code == 401
    assert _login(apps, user.correo, password).status_code == 200


def test_keys_are_hashed_and_lowercased(throttle_mod):
    key = throttle_mod.throttle_key("  Cajero@Ryva-Burgers.com ", "10.0.0.7")

    assert key == hashlib.sha256(b"cajero@ryva-burgers.com|10.0.0.7").hexdigest()
    assert key == throttle_mod.throttle_key("cajero@ryva-burgers.com", "10.0.0.7")
    assert "cajero" not in key


def test_login_works_when_throttle_store_fails(db_session, apps, seeded, use_store, caplog):
    use_store(BrokenAttemptStore())
    user, password = create_user(db_session, "CASHIER")

    with caplog.at_level(logging.WARNING):
        assert _login(apps, user.correo, "incorrecta-" + password).status_code == 401
        assert _login(apps, user.correo, password).status_code == 200

    assert "login throttle store unavailable" in caplog.text
    assert password not in caplog.text
