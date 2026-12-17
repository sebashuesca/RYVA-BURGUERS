"""Consultas de catálogo para administración."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from _common.models import Category, Modifier, ModifierGroup, Product, ProductModifierGroup


def list_categories(db: Session) -> list[Category]:
    return list(db.scalars(select(Category).order_by(Category.orden.asc(), Category.nombre.asc())))


def list_products(db: Session) -> list[Product]:
    return list(db.scalars(select(Product).order_by(Product.nombre.asc())))


def list_modifier_groups(db: Session) -> list[ModifierGroup]:
    return list(db.scalars(select(ModifierGroup).order_by(ModifierGroup.nombre.asc())))


def list_modifiers(db: Session) -> list[Modifier]:
    return list(db.scalars(select(Modifier).order_by(Modifier.nombre.asc())))


def list_product_group_links(db: Session, product_id: uuid.UUID) -> list[ProductModifierGroup]:
    return list(db.scalars(select(ProductModifierGroup).where(ProductModifierGroup.product_id == product_id)))


def find_product_group_link(db: Session, product_id: uuid.UUID, group_id: uuid.UUID) -> ProductModifierGroup | None:
    return db.scalar(
        select(ProductModifierGroup).where(
            ProductModifierGroup.product_id == product_id,
            ProductModifierGroup.group_id == group_id,
        )
    )
