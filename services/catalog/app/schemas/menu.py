"""Contratos HTTP del menú público (solo catalog)."""

from decimal import Decimal
import uuid

from pydantic import BaseModel, ConfigDict

from _common.schemas import CategoryOut

__all__ = ["CatalogCategoryOut", "CatalogModifierGroupOut", "CatalogModifierOut", "CatalogProductOut", "CategoryOut"]


class CatalogModifierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nombre: str
    precio_extra: Decimal


class CatalogModifierGroupOut(BaseModel):
    id: uuid.UUID
    nombre: str
    minimo: int
    maximo: int
    modifiers: list[CatalogModifierOut]


class CatalogProductOut(BaseModel):
    id: uuid.UUID
    nombre: str
    precio: Decimal
    disponible: bool
    modifier_groups: list[CatalogModifierGroupOut]


class CatalogCategoryOut(BaseModel):
    id: uuid.UUID
    nombre: str
    orden: int
    products: list[CatalogProductOut]
