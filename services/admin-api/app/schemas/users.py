"""Contratos HTTP de gestión de usuarios y roles (solo Admin API)."""

import uuid

from pydantic import BaseModel, EmailStr, Field

from _common.models import User
from _common.schemas import RoleOut, UserOut

__all__ = ["RoleOut", "UserCreateIn", "UserOut", "UserUpdateIn", "to_user_out"]


class UserCreateIn(BaseModel):
    role_id: uuid.UUID
    nombre: str = Field(min_length=2, max_length=120)
    correo: EmailStr
    password: str = Field(min_length=8, max_length=128)
    activo: bool = True
    must_change_password: bool = True


class UserUpdateIn(BaseModel):
    role_id: uuid.UUID | None = None
    nombre: str | None = Field(default=None, min_length=2, max_length=120)
    activo: bool | None = None
    must_change_password: bool | None = None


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
