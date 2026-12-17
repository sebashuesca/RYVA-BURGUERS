"""Día 7, Tarea 2: el alta de personal desde admin-api no se salta la rotación ni la política de contraseñas."""

import secrets
import uuid

import pytest
from sqlalchemy import select

from _common.domain.errors import InvalidCommandError
from _common.domain.password_policy import validate_new_password
from _common.models import Role
from tests.support.factories import auth_header, create_user_and_login, order_payload

ROTATION_DETAIL = "Solo el propio usuario puede completar la rotación de contraseña"


@pytest.fixture()
def admin_headers(db_session, apps, seeded):
    _, token = create_user_and_login(db_session, apps["identity"], "ADMIN")
    return auth_header(token)


@pytest.fixture()
def cashier_role_id(db_session):
    return str(db_session.scalar(select(Role).where(Role.nombre == "CASHIER")).id)


def _payload(role_id, **overrides):
    body = {
        "role_id": role_id,
        "nombre": "Personal Nuevo",
        "correo": f"personal.{uuid.uuid4().hex[:8]}@ryva-burgers.com",
        "password": secrets.token_urlsafe(16),
    }
    body.update(overrides)
    return body


def _create(apps, headers, body):
    return apps["admin"].post("/users", json=body, headers=headers)


def test_create_user_forces_rotation_even_if_false_sent(apps, seeded, admin_headers, cashier_role_id):
    body = _payload(cashier_role_id, must_change_password=False)

    resp = _create(apps, admin_headers, body)

    assert resp.status_code == 201, resp.text
    assert resp.json()["must_change_password"] is True
    login = apps["identity"].post("/login", json={"correo": body["correo"], "password": body["password"]})
    assert login.status_code == 200, login.text
    product, termino = seeded
    blocked = apps["orders"].post(
        "/orders", json=order_payload(product, termino), headers=auth_header(login.json()["access_token"])
    )
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "password_change_required"


def test_create_user_rejects_11_chars(apps, admin_headers, cashier_role_id):
    resp = _create(apps, admin_headers, _payload(cashier_role_id, password="a1b2c3d4e5f"))

    assert resp.status_code == 422


def test_create_user_rejects_email_local_part(apps, admin_headers, cashier_role_id):
    body = _payload(cashier_role_id, correo="maria.perez@ryva-burgers.com", password="Clave-maria.perez-9")

    resp = _create(apps, admin_headers, body)

    assert resp.status_code == 422
    assert resp.json()["code"] == "invalid_command"
    assert resp.json()["detail"] == "La nueva contraseña no puede contener el usuario del correo"


def test_patch_cannot_clear_must_change_password(apps, admin_headers, cashier_role_id):
    created = _create(apps, admin_headers, _payload(cashier_role_id)).json()

    resp = apps["admin"].patch(
        f"/users/{created['id']}", json={"must_change_password": False}, headers=admin_headers
    )

    assert resp.status_code == 422
    assert resp.json() == {"detail": ROTATION_DETAIL, "code": "invalid_command"}


def test_patch_can_require_rotation(db_session, apps, admin_headers):
    target, _ = create_user_and_login(db_session, apps["identity"], "CASHIER")

    resp = apps["admin"].patch(
        f"/users/{target.id}", json={"must_change_password": True}, headers=admin_headers
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["must_change_password"] is True


def test_policy_without_current_password_skips_same_as_current_rule():
    validate_new_password("Clave-larga-segura-1", current_password=None, correo="otra.persona@ryva-burgers.com")

    with pytest.raises(InvalidCommandError):
        validate_new_password("corta", current_password=None, correo="otra.persona@ryva-burgers.com")
