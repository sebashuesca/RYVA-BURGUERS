"""Arma el menú público (categorías -> productos -> grupos -> modificadores) en orden estable."""

import uuid

from sqlalchemy.orm import Session

from _common.models import Product
from ..repositories import menu_repository as repo
from ..schemas.menu import CatalogCategoryOut, CatalogModifierGroupOut, CatalogModifierOut, CatalogProductOut, CategoryOut


def _product_out(product: Product) -> CatalogProductOut:
    groups = []
    for link in sorted(product.modifier_groups, key=lambda g: g.group.nombre):
        group = link.group
        groups.append(
            CatalogModifierGroupOut(
                id=group.id,
                nombre=group.nombre,
                minimo=group.minimo,
                maximo=group.maximo,
                modifiers=[CatalogModifierOut.model_validate(m) for m in sorted(group.modifiers, key=lambda x: x.nombre)],
            )
        )
    return CatalogProductOut(
        id=product.id,
        nombre=product.nombre,
        precio=product.precio,
        disponible=product.disponible,
        modifier_groups=groups,
    )


def build_menu(db: Session) -> list[CatalogCategoryOut]:
    categories = repo.list_active_categories(db)
    by_category: dict[uuid.UUID, list[CatalogProductOut]] = {}
    for product in repo.list_available_products(db):
        by_category.setdefault(product.category_id, []).append(_product_out(product))
    return [
        CatalogCategoryOut(id=c.id, nombre=c.nombre, orden=c.orden, products=by_category.get(c.id, [])) for c in categories
    ]


def list_categories(db: Session) -> list[CategoryOut]:
    return [CategoryOut.model_validate(c) for c in repo.list_active_categories(db)]


def list_products(db: Session) -> list[CatalogProductOut]:
    """Productos disponibles en el mismo orden que el menú (por categoría)."""
    return [product for category in build_menu(db) for product in category.products]
