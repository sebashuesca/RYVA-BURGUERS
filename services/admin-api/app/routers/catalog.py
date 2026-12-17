"""Rutas de categorías, productos y vínculo producto ↔ grupos de modificadores."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from _common.db import get_db

from ..dependencies.auth import require_admin
from ..repositories import catalog_repository as repo
from ..schemas.catalog import (
    CategoryCreateIn,
    CategoryOut,
    CategoryUpdateIn,
    ProductCreateIn,
    ProductModifierGroupsAttachIn,
    ProductOut,
    ProductUpdateIn,
)
from ..services import catalog_service as svc

router = APIRouter(tags=["admin: catálogo"], dependencies=[Depends(require_admin)])


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(db: Session = Depends(get_db)) -> list[CategoryOut]:
    return [CategoryOut.model_validate(c) for c in repo.list_categories(db)]


@router.post("/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(payload: CategoryCreateIn, db: Session = Depends(get_db)) -> CategoryOut:
    return CategoryOut.model_validate(svc.create_category(db, payload))


@router.patch("/categories/{category_id}", response_model=CategoryOut)
def update_category(category_id: uuid.UUID, payload: CategoryUpdateIn, db: Session = Depends(get_db)) -> CategoryOut:
    return CategoryOut.model_validate(svc.update_category(db, category_id, payload))


@router.delete("/categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(category_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    svc.delete_category(db, category_id)


@router.get("/products", response_model=list[ProductOut])
def list_products(db: Session = Depends(get_db)) -> list[ProductOut]:
    return [ProductOut.model_validate(p) for p in repo.list_products(db)]


@router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(payload: ProductCreateIn, db: Session = Depends(get_db)) -> ProductOut:
    return ProductOut.model_validate(svc.create_product(db, payload))


@router.patch("/products/{product_id}", response_model=ProductOut)
def update_product(product_id: uuid.UUID, payload: ProductUpdateIn, db: Session = Depends(get_db)) -> ProductOut:
    return ProductOut.model_validate(svc.update_product(db, product_id, payload))


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(product_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    svc.delete_product(db, product_id)


@router.post("/products/{product_id}/modifier-groups", status_code=status.HTTP_200_OK)
def sync_product_modifier_groups(
    product_id: uuid.UUID, payload: ProductModifierGroupsAttachIn, db: Session = Depends(get_db)
) -> dict[str, list[uuid.UUID]]:
    return {"group_ids": svc.sync_product_modifier_groups(db, product_id, payload.group_ids)}


@router.delete("/products/{product_id}/modifier-groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def detach_product_modifier_group(product_id: uuid.UUID, group_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    svc.detach_product_modifier_group(db, product_id, group_id)
