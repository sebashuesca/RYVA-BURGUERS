"""Contratos HTTP de autenticación (solo identity)."""

import uuid

from pydantic import BaseModel, EmailStr, Field

from _common.models import User
from _common.schemas import UserOut

__all__ = ["LoginIn", "TokenOut", "UserOut", "to_user_out"]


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
