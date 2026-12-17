"""Consultas del menú público: solo categorías activas y productos disponibles."""

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from _common.models import Category, ModifierGroup, Product, ProductModifierGroup


def list_active_categories(db: Session) -> list[Category]:
    return list(
        db.scalars(
            select(Category).where(Category.activo.is_(True)).order_by(Category.orden.asc(), Category.nombre.asc())
        )
    )


def list_available_products(db: Session) -> list[Product]:
    return list(
        db.scalars(
            select(Product)
            .options(
                selectinload(Product.modifier_groups)
                .selectinload(ProductModifierGroup.group)
                .selectinload(ModifierGroup.modifiers)
            )
            .where(Product.disponible.is_(True))
            .order_by(Product.nombre.asc())
        )
    )
