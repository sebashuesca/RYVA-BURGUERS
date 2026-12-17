"""Día 6, Tarea 2: contrato actual de identity (/login, /me) y catalog (/menu, /categories, /products)."""

import secrets
import uuid

import pytest
from sqlalchemy import select

from _common.security.passwords import hash_password
from _common.models import Category, Product, Role, User
from tests.support.factories import auth_header


@pytest.fixture()
def account(db_session, seeded):
    """Cuenta CASHIER con contraseña efímera generada por prueba."""
    role = db_session.scalar(select(Role).where(Role.nombre == "CASHIER"))
    password = secrets.token_urlsafe(18)
    user = User(
        role_id=role.id,
        nombre="Caja Caracterizada",
        correo=f"caja.{uuid.uuid4().hex[:8]}@ryva-burgers.com",
        password_hash=hash_password(password),
        activo=True,
        must_change_password=False,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user, password


def _login(apps, correo, password):
    return apps["identity"].post("/login", json={"correo": correo, "password": password})


def test_login_returns_token_and_profile(apps, account):
    user, password = account

    resp = _login(apps, f"  {user.correo.upper()} ", password)

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"access_token", "token_type", "role", "user_id", "nombre", "must_change_password"}
    assert (body["token_type"], body["role"], body["user_id"], body["nombre"]) == ("bearer", "CASHIER", str(user.id), "Caja Caracterizada")
    assert body["must_change_password"] is False


@pytest.mark.parametrize("scenario", ["wrong_password", "unknown_email", "inactive"])
def test_login_failures_are_401_with_same_message(db_session, apps, account, scenario):
    user, password = account
    correo = user.correo
    if scenario == "wrong_password":
        password = password + "x"
    elif scenario == "unknown_email":
        correo = "nadie@ryva-burgers.com"
    else:
        db_session.get(User, user.id).activo = False
        db_session.commit()

    resp = _login(apps, correo, password)

    assert resp.status_code == 401 and resp.json()["detail"] == "Credenciales inválidas"


def test_login_validates_payload(apps):
    assert apps["identity"].post("/login", json={"correo": "no-es-correo", "password": "x"}).status_code == 422
    assert apps["identity"].post("/login", json={"correo": "a@b.com", "password": ""}).status_code == 422


def test_me_returns_profile_for_valid_token(apps, account):
    user, password = account
    token = _login(apps, user.correo, password).json()["access_token"]

    resp = apps["identity"].get("/me", headers=auth_header(token))

    assert resp.status_code == 200
    assert resp.json() == {
        "id": str(user.id),
        "role_id": str(user.role_id),
        "role_nombre": "CASHIER",
        "nombre": "Caja Caracterizada",
        "correo": user.correo,
        "activo": True,
        "must_change_password": False,
    }


def test_me_rejects_missing_and_invalid_tokens(apps):
    missing = apps["identity"].get("/me")
    invalid = apps["identity"].get("/me", headers=auth_header("no.es.jwt"))

    assert (missing.status_code, missing.json()["detail"]) == (401, "Autenticación requerida")
    assert (invalid.status_code, invalid.json()["detail"]) == (401, "Token inválido o usuario inactivo")


@pytest.fixture()
def hidden_catalog(db_session, seeded):
    """Oculta una categoría y un producto para comprobar los filtros públicos."""
    bebidas = db_session.scalar(select(Category).where(Category.nombre == "Bebidas"))
    bebidas.activo = False
    crispy = db_session.scalar(select(Product).where(Product.nombre == "RYVA Crispy Chicken"))
    crispy.disponible = False
    db_session.commit()


def test_menu_shows_only_active_categories_and_available_products_in_order(apps, hidden_catalog):
    resp = apps["catalog"].get("/menu")

    assert resp.status_code == 200
    menu = resp.json()
    assert [c["nombre"] for c in menu] == ["Hamburguesas", "Combos"]
    assert [p["nombre"] for p in menu[0]["products"]] == ["RYVA Clasica", "RYVA Doble Bacon"]
    combo = next(p for p in menu[1]["products"] if p["nombre"] == "Combo RYVA Clasica")
    assert set(combo) == {"id", "nombre", "precio", "disponible", "modifier_groups"}
    assert [g["nombre"] for g in combo["modifier_groups"]] == [
        "Acompanamiento de combo",
        "Extras de burger",
        "Tamano de bebida",
        "Termino de carne",
    ]
    extras = combo["modifier_groups"][1]
    assert (extras["minimo"], extras["maximo"]) == (0, 3)
    assert [m["nombre"] for m in extras["modifiers"]] == ["Carne extra", "Doble queso cheddar", "Guacamole", "Tocino ahumado"]
    assert set(extras["modifiers"][0]) == {"id", "nombre", "precio_extra"}


def test_categories_lists_only_active_in_order(apps, hidden_catalog):
    resp = apps["catalog"].get("/categories")

    assert resp.status_code == 200
    assert [(c["nombre"], c["orden"], c["activo"]) for c in resp.json()] == [("Hamburguesas", 1, True), ("Combos", 2, True)]


def test_products_flattens_menu_in_category_order(apps, hidden_catalog):
    resp = apps["catalog"].get("/products")

    assert resp.status_code == 200
    assert [p["nombre"] for p in resp.json()] == ["RYVA Clasica", "RYVA Doble Bacon", "Combo RYVA Clasica", "Combo RYVA Doble"]


def test_catalog_is_public(apps, seeded):
    for path in ("/menu", "/categories", "/products"):
        assert apps["catalog"].get(path).status_code == 200
