"""Consultas de productos necesarias para dar de alta un pedido."""

from collections.abc import Iterable
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import ModifierGroup, Product, ProductModifierGroup


def load_products_for_order(db: Session, product_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Product]:
    """Productos con sus grupos y modificadores ofrecidos, indexados por id."""
    products = db.scalars(
        select(Product)
        .options(
            selectinload(Product.modifier_groups)
            .selectinload(ProductModifierGroup.group)
            .selectinload(ModifierGroup.modifiers)
        )
        .where(Product.id.in_(set(product_ids)))
    ).all()
    return {p.id: p for p in products}
