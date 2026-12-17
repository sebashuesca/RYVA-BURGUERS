"""Factories de datos de prueba. Las credenciales son efímeras (generadas por prueba)."""

import secrets
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from _common.auth import hash_password
from _common.models import Modifier, Product, Role, User


def create_user_and_login(
    db_session: Session, identity_client: TestClient, role_name: str
) -> tuple[User, str]:
    role = db_session.scalar(select(Role).where(Role.nombre == role_name))
    assert role is not None, f"Rol {role_name} no sembrado"
    ephemeral_secret = secrets.token_urlsafe(20)
    email = f"{role_name.lower()}.{uuid.uuid4().hex[:8]}@ryva-burgers.com"
    user = User(
        role_id=role.id,
        nombre=f"Test {role_name}",
        correo=email,
        password_hash=hash_password(ephemeral_secret),
        activo=True,
        must_change_password=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    resp = identity_client.post("/login", json={"correo": email, "password": ephemeral_secret})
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


def create_web_order(orders_client: TestClient, product: Product, termino: Modifier, payment_method: str) -> dict:
    resp = orders_client.post("/orders", json=order_payload(product, termino, payment_method=payment_method))
    assert resp.status_code == 201, resp.text
    return resp.json()
