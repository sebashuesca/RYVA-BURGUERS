"""Día 7, Tarea 4: límite de intentos de login (unidad, con store en memoria)."""

import hashlib
import logging

import pytest

from _common.domain.errors import TooManyAttempts
from tests.support.factories import create_user

WINDOW_SECONDS = 900


class FakeAttemptStore:
    """Contador compartido en memoria: `register_attempt` reserva y devuelve el total incluido este intento."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def register_attempt(self, key: str, window_seconds: int) -> int:
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    def ttl_seconds(self, key: str) -> int | None:
        return WINDOW_SECONDS if key in self.counts else None

    def reset(self, key: str) -> None:
        self.counts.pop(key, None)


class BrokenAttemptStore:
    def register_attempt(self, key: str, window_seconds: int) -> int:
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


def test_concurrent_reservations_decide_on_reserved_count(throttle_mod):
    """6 intentos simultáneos (todos reservan antes de verificar) -> exactamente un 429."""
    store = FakeAttemptStore()
    throttles = [throttle_mod.LoginThrottle(store) for _ in range(6)]
    blocked = 0

    for throttle in throttles:  # ninguna verificación ni reset entre reservas
        try:
            throttle.reserve("misma-clave")
        except TooManyAttempts as exc:
            blocked += 1
            assert exc.retry_after == WINDOW_SECONDS

    assert blocked == 1
    assert store.counts["misma-clave"] == 6


def test_rotation_policy_failures_do_not_lock_user(db_session, apps, seeded, use_store):
    """M2: con la contraseña actual correcta, una nueva que no cumple la política da 422, nunca 429."""
    use_store(FakeAttemptStore())
    user, password = create_user(db_session, "CASHIER", must_change_password=True)
    token = _login(apps, user.correo, password).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    for _ in range(7):
        resp = apps["identity"].post(
            "/password/change", json={"current_password": password, "new_password": "corta"}, headers=headers
        )
        assert resp.status_code == 422, resp.text

    ok = apps["identity"].post(
        "/password/change",
        json={"current_password": password, "new_password": "rotada-" + hashlib.sha256(password.encode()).hexdigest()},
        headers=headers,
    )
    assert ok.status_code == 200, ok.text


def test_wrong_current_password_still_locks_after_policy_failures(db_session, apps, seeded, use_store):
    """M2: los fallos de política no cuentan, pero la contraseña actual errónea sí sigue bloqueando."""
    use_store(FakeAttemptStore())
    user, password = create_user(db_session, "CASHIER", must_change_password=True)
    token = _login(apps, user.correo, password).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    wrong = {"current_password": "incorrecta-" + password, "new_password": "rotada-" + password[::-1] * 2}

    apps["identity"].post("/password/change", json={"current_password": password, "new_password": "corta"}, headers=headers)
    for _ in range(5):
        assert apps["identity"].post("/password/change", json=wrong, headers=headers).status_code == 401
    assert apps["identity"].post("/password/change", json=wrong, headers=headers).status_code == 429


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
