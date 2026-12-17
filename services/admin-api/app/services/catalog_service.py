"""Casos de uso de categorías, productos y su vínculo con grupos de modificadores."""

import uuid

from sqlalchemy.orm import Session

from _common.domain.errors import NotFoundError
from _common.models import Category, ModifierGroup, Product, ProductModifierGroup

from ..repositories import catalog_repository as repo
from ..repositories.base import get_or_raise
from ..schemas.catalog import CategoryCreateIn, CategoryUpdateIn, ProductCreateIn, ProductUpdateIn
from .common import apply_updates, commit_or_conflict


def list_categories(db: Session) -> list[Category]:
    return repo.list_categories(db)


def list_products(db: Session) -> list[Product]:
    return repo.list_products(db)


def create_category(db: Session, payload: CategoryCreateIn) -> Category:
    category = Category(nombre=payload.nombre.strip(), orden=payload.orden, activo=payload.activo)
    db.add(category)
    commit_or_conflict(db, "Categoría duplicada")
    db.refresh(category)
    return category


def update_category(db: Session, category_id: uuid.UUID, payload: CategoryUpdateIn) -> Category:
    category = get_or_raise(db, Category, category_id, "Categoría")
    apply_updates(category, payload.model_dump(exclude_unset=True))
    commit_or_conflict(db, "Nombre de categoría duplicado")
    db.refresh(category)
    return category


def delete_category(db: Session, category_id: uuid.UUID) -> None:
    db.delete(get_or_raise(db, Category, category_id, "Categoría"))
    commit_or_conflict(db, "No se puede eliminar la categoría porque tiene productos asociados")


def create_product(db: Session, payload: ProductCreateIn) -> Product:
    get_or_raise(db, Category, payload.category_id, "Categoría")
    product = Product(
        category_id=payload.category_id,
        nombre=payload.nombre.strip(),
        precio=payload.precio,
        disponible=payload.disponible,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


def update_product(db: Session, product_id: uuid.UUID, payload: ProductUpdateIn) -> Product:
    product = get_or_raise(db, Product, product_id, "Producto")
    updates = payload.model_dump(exclude_unset=True)
    if "category_id" in updates:
        get_or_raise(db, Category, updates["category_id"], "Categoría")
    apply_updates(product, updates)
    db.commit()
    db.refresh(product)
    return product


def delete_product(db: Session, product_id: uuid.UUID) -> None:
    db.delete(get_or_raise(db, Product, product_id, "Producto"))
    commit_or_conflict(db, "No se puede eliminar el producto porque tiene pedidos asociados")


def sync_product_modifier_groups(db: Session, product_id: uuid.UUID, group_ids: list[uuid.UUID]) -> list[uuid.UUID]:
    """Reemplaza los grupos del producto por `group_ids` (sin duplicados, en orden)."""
    get_or_raise(db, Product, product_id, "Producto")
    unique_ids = list(dict.fromkeys(group_ids))
    for group_id in unique_ids:
        get_or_raise(db, ModifierGroup, group_id, "Grupo de modificadores")

    for link in repo.list_product_group_links(db, product_id):
        db.delete(link)
    db.flush()
    for group_id in unique_ids:
        db.add(ProductModifierGroup(product_id=product_id, group_id=group_id))
    db.commit()
    return unique_ids


def detach_product_modifier_group(db: Session, product_id: uuid.UUID, group_id: uuid.UUID) -> None:
    link = repo.find_product_group_link(db, product_id, group_id)
    if link is None:
        raise NotFoundError("Asociación no encontrada")
    db.delete(link)
    db.commit()
