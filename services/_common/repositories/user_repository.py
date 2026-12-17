"""Consultas de usuarios activos (con su rol cargado) para autenticación."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..models import User


def normalize_email(correo: str) -> str:
    return correo.strip().lower()


def get_active_user_by_email(db: Session, correo: str) -> User | None:
    return db.scalar(
        select(User).options(joinedload(User.role)).where(User.correo == normalize_email(correo), User.activo.is_(True))
    )


def get_active_user_by_id(db: Session, user_id: uuid.UUID) -> User | None:
    return db.scalar(select(User).options(joinedload(User.role)).where(User.id == user_id, User.activo.is_(True)))


def get_active_user_for_update(db: Session, user_id: uuid.UUID) -> User | None:
    """Bloquea la fila (SELECT ... FOR UPDATE) para cambiar credenciales sin carreras."""
    return db.scalar(
        select(User)
        .options(joinedload(User.role))
        .where(User.id == user_id, User.activo.is_(True))
        .with_for_update()
    )
