"""Factories de datos de prueba. Las credenciales son efímeras (generadas por prueba)."""

import secrets
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from _common.models import Modifier, Product, Role, User
from _common.security.passwords import hash_password


NON_SEEDED_ROLES = frozenset({"CUSTOMER"})


def _get_role(db_session: Session, role_name: str) -> Role:
    role = db_session.scalar(select(Role).where(Role.nombre == role_name))
    if role is None and role_name in NON_SEEDED_ROLES:
        # Rol de cliente: no forma parte del seed de personal; se crea solo para pruebas.
        role = Role(nombre=role_name)
        db_session.add(role)
        db_session.commit()
    assert role is not None, f"Rol {role_name} no sembrado"
    return role


def create_user(
    db_session: Session, role_name: str, *, must_change_password: bool = False
) -> tuple[User, str]:
    """Crea un usuario activo con contraseña efímera. Por defecto ya rotado (personal operativo)."""
    role = _get_role(db_session, role_name)
    ephemeral_secret = secrets.token_urlsafe(20)
    user = User(
        role_id=role.id,
        nombre=f"Test {role_name}",
        correo=f"{role_name.lower()}.{uuid.uuid4().hex[:8]}@ryva-burgers.com",
        password_hash=hash_password(ephemeral_secret),
        activo=True,
        must_change_password=must_change_password,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user, ephemeral_secret


def create_user_and_login(
    db_session: Session, identity_client: TestClient, role_name: str, *, must_change_password: bool = False
) -> tuple[User, str]:
    user, ephemeral_secret = create_user(db_session, role_name, must_change_password=must_change_password)
    resp = identity_client.post("/login", json={"correo": user.correo, "password": ephemeral_secret})
    assert resp.status_code == 200, resp.text
    return user, resp.json()["access_token"]


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def seeded_clasica_and_termino(db_session: Session) -> tuple[Product, Modifier]:
    product = db_session.scalar(select(Product).where(Product.nombre == "RYVA Clasica"))
    termino = db_session.scalar(select(Modifier).where(Modifier.nombre == "Termino medio"))
    assert product is not None and termino is not None
    return product, termino


def order_payload(
    product: Product,
    termino: Modifier,
    *,
    payment_method: str = "CASH",
    origen: str = "WEB",
    cantidad: int = 1,
    idempotency_key: str | None = None,
) -> dict:
    return {
        "origen": origen,
        "payment_method": payment_method,
        "idempotency_key": idempotency_key or f"test-{uuid.uuid4()}",
        "items": [
            {"product_id": str(product.id), "cantidad": cantidad, "modifier_ids": [str(termino.id)]}
        ],
    }


def order_token_header(order: dict) -> dict[str, str]:
    """Cabecera con el token de seguimiento devuelto una sola vez al crear el pedido."""
    return {"X-Order-Token": order["tracking_token"]}


def create_web_order(orders_client: TestClient, product: Product, termino: Modifier, payment_method: str) -> dict:
    resp = orders_client.post("/orders", json=order_payload(product, termino, payment_method=payment_method))
    assert resp.status_code == 201, resp.text
    return resp.json()
