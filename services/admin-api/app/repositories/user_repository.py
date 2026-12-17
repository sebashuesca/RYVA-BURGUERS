"""Consultas de usuarios y roles."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from _common.models import Role, User


def list_roles(db: Session) -> list[Role]:
    return list(db.scalars(select(Role).order_by(Role.nombre.asc())))


def list_users(db: Session) -> list[User]:
    return list(db.scalars(select(User).options(joinedload(User.role)).order_by(User.nombre.asc())))


def get_user_with_role(db: Session, user_id: uuid.UUID) -> User | None:
    return db.scalar(select(User).options(joinedload(User.role)).where(User.id == user_id))


def get_user_for_update(db: Session, user_id: uuid.UUID) -> User | None:
    """Bloquea la fila (activa o no) para que la edición no compita con un cambio de contraseña."""
    return db.scalar(select(User).options(joinedload(User.role)).where(User.id == user_id).with_for_update())
