"""Contratos HTTP de autenticación (solo identity)."""

import uuid

from pydantic import BaseModel, EmailStr, Field

from _common.models import User
from _common.schemas import UserOut

__all__ = ["LoginIn", "PasswordChangeIn", "PendingUserOut", "TokenOut", "UserOut", "to_me_out", "to_user_out"]


class LoginIn(BaseModel):
    correo: EmailStr
    password: str = Field(min_length=1)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    user_id: uuid.UUID
    nombre: str
    must_change_password: bool


class PendingUserOut(BaseModel):
    """Estado mínimo de un usuario con rotación pendiente: sin datos operativos."""

    id: uuid.UUID
    role: str | None
    must_change_password: bool


class PasswordChangeIn(BaseModel):
    # Límites amplios aquí; la política (12-128, distinta, sin usuario del correo) es de dominio.
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)


def to_me_out(user: User) -> "UserOut | PendingUserOut":
    if user.must_change_password:
        return PendingUserOut(id=user.id, role=user.role.nombre if user.role else None, must_change_password=True)
    return to_user_out(user)


def to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        role_id=user.role_id,
        role_nombre=user.role.nombre if user.role else None,
        nombre=user.nombre,
        correo=user.correo,
        activo=user.activo,
        must_change_password=user.must_change_password,
    )
