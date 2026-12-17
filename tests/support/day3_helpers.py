"""Helpers de la suite del Día 3 (catálogo sembrado y usuarios con correo explícito)."""

import secrets

from sqlalchemy import select

from _common.models import Modifier, Product, Role, User
from _common.security.passwords import hash_password

def get_seeded_product_and_modifiers(db_session):
    """Obtiene producto 'RYVA Clasica' y sus modificadores sembrados."""
    product = db_session.scalar(select(Product).where(Product.nombre == "RYVA Clasica"))
    assert product is not None

    termino_medio = db_session.scalar(
        select(Modifier).where(Modifier.nombre == "Termino medio")
    )
    bien_cocida = db_session.scalar(
        select(Modifier).where(Modifier.nombre == "Bien cocida")
    )
    tocino = db_session.scalar(select(Modifier).where(Modifier.nombre == "Tocino ahumado"))
    queso = db_session.scalar(select(Modifier).where(Modifier.nombre == "Doble queso cheddar"))
    carne_extra = db_session.scalar(select(Modifier).where(Modifier.nombre == "Carne extra"))
    guacamole = db_session.scalar(select(Modifier).where(Modifier.nombre == "Guacamole"))
    assert all([termino_medio, bien_cocida, tocino, queso, carne_extra, guacamole])

    return {
        "product": product,
        "termino_medio": termino_medio,
        "bien_cocida": bien_cocida,
        "tocino": tocino,
        "queso": queso,
        "carne_extra": carne_extra,
        "guacamole": guacamole,
    }


def create_user_with_email_and_login(db_session, identity_client, role_name: str, email: str) -> tuple[User, str]:
    role = db_session.scalar(select(Role).where(Role.nombre == role_name))
    assert role is not None
    ephemeral_secret = secrets.token_urlsafe(20)
    user = User(
        role_id=role.id,
        nombre=f"Test {role_name}",
        correo=email,
        password_hash=hash_password(ephemeral_secret),
        activo=True,
        must_change_password=False,  # personal ya rotado (Día 6: la rotación pendiente bloquea)
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    resp = identity_client.post(
        "/login",
        json={"correo": email, "password": ephemeral_secret},
    )
    assert resp.status_code == 200
    return user, resp.json()["access_token"]
