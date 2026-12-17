"""Contratos HTTP de gestión de catálogo (solo Admin API)."""

from decimal import Decimal
import uuid

from pydantic import BaseModel, ConfigDict, Field

from _common.schemas import CategoryOut

__all__ = [
    "CategoryCreateIn",
    "CategoryOut",
    "CategoryUpdateIn",
    "ModifierCreateIn",
    "ModifierGroupCreateIn",
    "ModifierGroupOut",
    "ModifierGroupUpdateIn",
    "ModifierOut",
    "ModifierUpdateIn",
    "ProductCreateIn",
    "ProductModifierGroupsAttachIn",
    "ProductOut",
    "ProductUpdateIn",
]


class CategoryCreateIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=100)
    orden: int = 0
    activo: bool = True


class CategoryUpdateIn(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=100)
    orden: int | None = None
    activo: bool | None = None


class ProductCreateIn(BaseModel):
    category_id: uuid.UUID
    nombre: str = Field(min_length=1, max_length=150)
    precio: Decimal = Field(ge=Decimal("0.00"), decimal_places=2)
    disponible: bool = True


class ProductUpdateIn(BaseModel):
    category_id: uuid.UUID | None = None
    nombre: str | None = Field(default=None, min_length=1, max_length=150)
    precio: Decimal | None = Field(default=None, ge=Decimal("0.00"), decimal_places=2)
    disponible: bool | None = None


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category_id: uuid.UUID
    nombre: str
    precio: Decimal
    disponible: bool


class ModifierGroupCreateIn(BaseModel):
    nombre: str = Field(min_length=1, max_length=100)
    minimo: int = Field(default=0, ge=0)
    maximo: int = Field(default=1, ge=0)


class ModifierGroupUpdateIn(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=100)
    minimo: int | None = Field(default=None, ge=0)
    maximo: int | None = Field(default=None, ge=0)


class ModifierGroupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nombre: str
    minimo: int
    maximo: int


class ModifierCreateIn(BaseModel):
    group_id: uuid.UUID
    nombre: str = Field(min_length=1, max_length=120)
    precio_extra: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"), decimal_places=2)


class ModifierUpdateIn(BaseModel):
    group_id: uuid.UUID | None = None
    nombre: str | None = Field(default=None, min_length=1, max_length=120)
    precio_extra: Decimal | None = Field(default=None, ge=Decimal("0.00"), decimal_places=2)


class ModifierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    group_id: uuid.UUID
    nombre: str
    precio_extra: Decimal


class ProductModifierGroupsAttachIn(BaseModel):
    group_ids: list[uuid.UUID]
