"""Día 7, Tarea 1: los tokens llevan versión y se revocan al rotar o al editar al usuario."""

import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import select

from _common.models import Role, User
from _common.security.tokens import _jwt_settings
from tests.support.factories import auth_header, create_user, create_user_and_login, order_payload

NEW_PASSWORD = "nueva-" + uuid.uuid4().hex  # efímera, generada por corrida


def _decode(token: str) -> dict:
    secret, algorithm, _ = _jwt_settings()
    return jwt.decode(token, secret, algorithms=[algorithm])


def _legacy_token(user: User) -> str:
    """Token emitido antes del Día 7: sin claim `ver`."""
    secret, algorithm, _ = _jwt_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": "CASHIER",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=10)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm=algorithm)


def _calls(apps, seeded, token):
    product, termino = seeded
    return {
        "identity /me": lambda: apps["identity"].get("/me", headers=auth_header(token)),
        "orders /pos": lambda: apps["orders"].post(
            "/pos", json=order_payload(product, termino, origen="POS", idempotency_key="pos-" + uuid.uuid4().hex),
            headers=auth_header(token),
        ),
        "admin /orders": lambda: apps["admin"].get("/orders", headers=auth_header(token)),
        "kitchen /tickets": lambda: apps["kitchen"].get("/tickets", headers=auth_header(token)),
    }


def test_token_carries_version_claim(db_session, apps, seeded):
    _, token = create_user_and_login(db_session, apps["identity"], "CASHIER")

    assert _decode(token)["ver"] == 0


def test_old_token_rejected_everywhere_after_rotation(db_session, apps, seeded):
    user, password = create_user(db_session, "ADMIN", must_change_password=True)
    login = apps["identity"].post("/login", json={"correo": user.correo, "password": password})
    token_a = login.json()["access_token"]

    changed = apps["identity"].post(
        "/password/change",
        json={"current_password": password, "new_password": NEW_PASSWORD},
        headers=auth_header(token_a),
    )
    assert changed.status_code == 200, changed.text
    token_b = changed.json()["access_token"]

    for name, call in _calls(apps, seeded, token_a).items():
        assert call().status_code == 401, name
    assert apps["identity"].get("/me", headers=auth_header(token_b)).status_code == 200
    assert apps["admin"].get("/orders", headers=auth_header(token_b)).status_code == 200


def _admin_patch(apps, admin_token, user_id, body):
    return apps["admin"].patch(f"/users/{user_id}", json=body, headers=auth_header(admin_token))


@pytest.mark.parametrize("kind", ["activo", "role", "must_change_password"])
def test_admin_patch_bumps_token_version(db_session, new_session, apps, seeded, kind):
    _, admin_token = create_user_and_login(db_session, apps["identity"], "ADMIN")
    target, target_token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    kitchen_role = db_session.scalar(select(Role).where(Role.nombre == "KITCHEN"))
    body = {
        "activo": {"activo": False},
        "role": {"role_id": str(kitchen_role.id)},
        "must_change_password": {"must_change_password": True},
    }[kind]
    assert apps["identity"].get("/me", headers=auth_header(target_token)).status_code == 200

    resp = _admin_patch(apps, admin_token, target.id, body)

    assert resp.status_code == 200, resp.text
    assert apps["identity"].get("/me", headers=auth_header(target_token)).status_code == 401
    with new_session() as session:
        assert session.get(User, target.id).token_version == 1


def test_admin_patch_without_sensitive_change_keeps_token(db_session, new_session, apps, seeded):
    _, admin_token = create_user_and_login(db_session, apps["identity"], "ADMIN")
    target, target_token = create_user_and_login(db_session, apps["identity"], "CASHIER")

    # Cambiar solo el nombre, o reenviar el mismo valor de `activo`, no revoca la sesión.
    assert _admin_patch(apps, admin_token, target.id, {"nombre": "Nuevo Nombre"}).status_code == 200
    assert _admin_patch(apps, admin_token, target.id, {"activo": True}).status_code == 200

    assert apps["identity"].get("/me", headers=auth_header(target_token)).status_code == 200
    with new_session() as session:
        assert session.get(User, target.id).token_version == 0


@pytest.mark.parametrize("field", ["must_change_password", "activo", "role_id"])
def test_admin_patch_explicit_null_is_no_change(db_session, new_session, apps, seeded, field):
    _, admin_token = create_user_and_login(db_session, apps["identity"], "ADMIN")
    target, target_token = create_user_and_login(db_session, apps["identity"], "CASHIER")
    before = {"must_change_password": target.must_change_password, "activo": target.activo, "role_id": target.role_id}

    resp = _admin_patch(apps, admin_token, target.id, {field: None})

    assert resp.status_code == 200, resp.text
    assert apps["identity"].get("/me", headers=auth_header(target_token)).status_code == 200
    with new_session() as session:
        stored = session.get(User, target.id)
        assert stored.token_version == 0
        assert getattr(stored, field) == before[field]


def test_legacy_token_without_ver_accepted_while_version_zero(db_session, new_session, apps, seeded):
    user, _ = create_user(db_session, "CASHIER")
    legacy = _legacy_token(user)

    assert apps["identity"].get("/me", headers=auth_header(legacy)).status_code == 200

    with new_session() as session:
        stored = session.get(User, user.id)
        stored.token_version = 1
        session.commit()
    assert apps["identity"].get("/me", headers=auth_header(legacy)).status_code == 401
