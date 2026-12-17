"""Casos de uso de gestión de usuarios."""

import uuid

from sqlalchemy.orm import Session

from _common.security.passwords import hash_password
from _common.domain.errors import InvalidCommandError, NotFoundError
from _common.domain.password_policy import validate_new_password
from _common.models import Role, User

from _common.domain.session_policy import bump_token_version

from ..repositories import user_repository as repo
from ..repositories.base import get_or_raise
from ..schemas.users import UserCreateIn, UserUpdateIn
from .common import apply_updates, commit_or_conflict


# Cambiar cualquiera de estos campos revoca las sesiones vigentes del usuario.
_SESSION_FIELDS = ("activo", "role_id", "must_change_password")


def list_roles(db: Session) -> list[Role]:
    return repo.list_roles(db)


def list_users(db: Session) -> list[User]:
    return repo.list_users(db)


def create_user(db: Session, payload: UserCreateIn) -> User:
    role = get_or_raise(db, Role, payload.role_id, "Rol")
    correo = str(payload.correo).strip().lower()
    validate_new_password(payload.password, current_password=None, correo=correo)
    user = User(
        role_id=role.id,
        nombre=payload.nombre.strip(),
        correo=correo,
        password_hash=hash_password(payload.password),
        activo=payload.activo,
        must_change_password=True,
    )
    db.add(user)
    commit_or_conflict(db, "Correo ya registrado")
    db.refresh(user)
    user.role = role
    return user


def update_user(db: Session, user_id: uuid.UUID, payload: UserUpdateIn) -> User:
    # Un null explícito equivale a "sin cambio": ningún campo editable admite NULL.
    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    if updates.get("must_change_password", True) is False:
        raise InvalidCommandError("Solo el propio usuario puede completar la rotación de contraseña")
    try:
        # Fila bloqueada: el incremento de token_version no compite con un cambio de contraseña.
        user = repo.get_user_for_update(db, user_id)
        if user is None:
            raise NotFoundError("Usuario no encontrado")
        if "role_id" in updates:
            get_or_raise(db, Role, updates["role_id"], "Rol")
        if any(field in updates and updates[field] != getattr(user, field) for field in _SESSION_FIELDS):
            bump_token_version(user)
        apply_updates(user, updates)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.expire(user, ["role"])
    reloaded = repo.get_user_with_role(db, user_id)
    assert reloaded is not None
    return reloaded
