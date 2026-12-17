"""Rutas públicas del catálogo (sin autenticación)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from _common.db import get_db

from ..schemas.menu import CatalogCategoryOut, CatalogProductOut, CategoryOut
from ..services import menu_service

router = APIRouter(tags=["catalog"])


@router.get("/menu", response_model=list[CatalogCategoryOut])
def get_menu(db: Session = Depends(get_db)) -> list[CatalogCategoryOut]:
    return menu_service.build_menu(db)


@router.get("/categories", response_model=list[CategoryOut])
def get_categories(db: Session = Depends(get_db)) -> list[CategoryOut]:
    return menu_service.list_categories(db)


@router.get("/products", response_model=list[CatalogProductOut])
def get_products(db: Session = Depends(get_db)) -> list[CatalogProductOut]:
    return menu_service.list_products(db)
