"""Día 6, Tarea 3: `must_change_password` bloquea todo hasta rotar; la rotación es atómica."""

import uuid

import pytest
from sqlalchemy import select

from _common.models import User
from _common.security.passwords import verify_password
from tests.support.factories import auth_header, create_user, order_payload

NEW_PASSWORD = "nueva-" + uuid.uuid4().hex  # efímera, generada por corrida


@pytest.fixture()
def pending(db_session, apps, seeded):
    """Un usuario pendiente de rotación por rol, con su contraseña efímera y su token de login."""
    accounts = {}
    for role in ("ADMIN", "CASHIER", "KITCHEN"):
        user, password = create_user(db_session, role, must_change_password=True)
        resp = apps["identity"].post("/login", json={"correo": user.correo, "password": password})
        assert resp.status_code == 200 and resp.json()["must_change_password"] is True
        accounts[role] = {"user": user, "password": password, "token": resp.json()["access_token"]}
    return accounts


def _protected_calls(apps, seeded, tokens):
    product, termino = seeded
    return {
        "orders /pos": lambda: apps["orders"].post("/pos", json=order_payload(product, termino), headers=auth_header(tokens["CASHIER"])),
        "orders web con token": lambda: apps["orders"].post("/orders", json=order_payload(product, termino), headers=auth_header(tokens["CASHIER"])),
        "admin /orders": lambda: apps["admin"].get("/orders", headers=auth_header(tokens["ADMIN"])),
        "admin /users": lambda: apps["admin"].get("/users", headers=auth_header(tokens["ADMIN"])),
        "kitchen /tickets": lambda: apps["kitchen"].get("/tickets", headers=auth_header(tokens["KITCHEN"])),
        "kitchen /stream": lambda: apps["kitchen"].get("/stream", headers=auth_header(tokens["KITCHEN"])),
    }


def _change(apps, token, current, new):
    return apps["identity"].post(
        "/password/change", json={"current_password": current, "new_password": new}, headers=auth_header(token)
    )


def test_pending_rotation_blocks_every_protected_endpoint(apps, seeded, pending):
    tokens = {role: acc["token"] for role, acc in pending.items()}

    for name, call in _protected_calls(apps, seeded, tokens).items():
        resp = call()
        assert resp.status_code == 403, f"{name}: {resp.status_code} {resp.text}"
        assert resp.json()["code"] == "password_change_required", name


def test_me_exposes_only_minimal_state_before_rotation(apps, pending):
    acc = pending["CASHIER"]

    resp = apps["identity"].get("/me", headers=auth_header(acc["token"]))

    assert resp.status_code == 200
    assert resp.json() == {"id": str(acc["user"].id), "role": "CASHIER", "must_change_password": True}


def test_wrong_current_password_is_401_and_changes_nothing(new_session, apps, pending):
    acc = pending["KITCHEN"]

    resp = _change(apps, acc["token"], acc["password"] + "x", NEW_PASSWORD)

    assert resp.status_code == 401 and resp.json()["code"] == "invalid_credentials"
    with new_session() as session:
        user = session.get(User, acc["user"].id)
        assert user.must_change_password is True and verify_password(acc["password"], user.password_hash)


@pytest.mark.parametrize(
    "make_new, reason",
    [
        (lambda acc: "corta-11ch", "al menos 12"),
        (lambda acc: "x" * 129, "como máximo 128"),
        (lambda acc: acc["password"], "distinta de la actual"),
        (lambda acc: "Seguro-" + acc["user"].correo.split("@")[0].upper() + "-2026", "usuario del correo"),
    ],
    ids=["too_short", "too_long", "same_as_current", "contains_email_user"],
)
def test_password_policy_rejects_weak_passwords_without_changes(new_session, apps, pending, make_new, reason):
    acc = pending["ADMIN"]

    resp = _change(apps, acc["token"], acc["password"], make_new(acc))

    assert resp.status_code == 422 and resp.json()["code"] == "invalid_command"
    assert reason in resp.json()["detail"]
    with new_session() as session:
        user = session.get(User, acc["user"].id)
        assert user.must_change_password is True and verify_password(acc["password"], user.password_hash)


def test_full_rotation_flow_unlocks_all_services(new_session, apps, seeded, pending):
    tokens = {}
    for role, acc in pending.items():
        resp = _change(apps, acc["token"], acc["password"], NEW_PASSWORD)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["must_change_password"] is False and body["role"] == role
        tokens[role] = body["access_token"]

    for name, call in _protected_calls(apps, seeded, tokens).items():
        if name == "kitchen /stream":
            continue  # stream infinito: su RBAC se cubre en las pruebas del KDS
        assert call().status_code in (200, 201), name

    acc = pending["CASHIER"]
    old_login = apps["identity"].post("/login", json={"correo": acc["user"].correo, "password": acc["password"]})
    new_login = apps["identity"].post("/login", json={"correo": acc["user"].correo, "password": NEW_PASSWORD})
    assert old_login.status_code == 401
    assert new_login.status_code == 200 and new_login.json()["must_change_password"] is False
    me = apps["identity"].get("/me", headers=auth_header(new_login.json()["access_token"]))
    assert me.json()["correo"] == acc["user"].correo and me.json()["must_change_password"] is False
    # Contrato del Día 7: rotar revoca el token emitido antes (versión distinta); el nuevo sí sirve.
    assert apps["admin"].get("/orders", headers=auth_header(pending["ADMIN"]["token"])).status_code == 401
    assert apps["admin"].get("/orders", headers=auth_header(tokens["ADMIN"])).status_code == 200


def test_rotated_user_can_rotate_again_with_policy(apps, pending):
    acc = pending["CASHIER"]
    token = _change(apps, acc["token"], acc["password"], NEW_PASSWORD).json()["access_token"]

    again = _change(apps, token, NEW_PASSWORD, NEW_PASSWORD + "-2")

    assert again.status_code == 200 and again.json()["must_change_password"] is False


def test_password_change_requires_authentication(apps):
    resp = apps["identity"].post("/password/change", json={"current_password": "a" * 12, "new_password": "b" * 12})
    assert resp.status_code == 401


def test_rotation_is_atomic_when_commit_fails(db_session, new_session, identity_module, seeded):
    user, password = create_user(db_session, "CASHIER", must_change_password=True)
    service = identity_module("services.password_service")
    throttle_mod = identity_module("services.login_throttle")

    class _NoAttempts:
        def failures(self, key):
            return 0

        def record_failure(self, key, window_seconds):
            return None

        def reset(self, key):
            return None

    class _Boom(RuntimeError):
        pass

    with new_session() as session:
        def _fail():
            raise _Boom("fallo simulado al confirmar")

        session.commit = _fail
        with pytest.raises(_Boom):
            service.change_password(
                session, user.id, password, NEW_PASSWORD, throttle=throttle_mod.LoginThrottle(_NoAttempts())
            )

    with new_session() as session:
        stored = session.scalar(select(User).where(User.id == user.id))
        assert stored.must_change_password is True
        assert verify_password(password, stored.password_hash)
        assert not verify_password(NEW_PASSWORD, stored.password_hash)
