from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from _common.db import get_db
from _common.health import create_service_app
from _common.models import Category
from _common.schemas import CatalogCategoryOut, CatalogProductOut, CategoryOut

from .services.menu_service import build_menu

app = create_service_app(
    service_name="catalog",
    description="Servicio de catalogo publico, categorias, productos y modificadores.",
    root_path="/api/catalog",
)


@app.get("/menu", response_model=list[CatalogCategoryOut])
def get_menu(db: Session = Depends(get_db)) -> list[CatalogCategoryOut]:
    return build_menu(db)


@app.get("/categories", response_model=list[CategoryOut])
def get_categories(db: Session = Depends(get_db)) -> list[CategoryOut]:
    rows = db.scalars(
        select(Category)
        .where(Category.activo.is_(True))
        .order_by(Category.orden.asc(), Category.nombre.asc())
    ).all()
    return [CategoryOut.model_validate(c) for c in rows]


@app.get("/products", response_model=list[CatalogProductOut])
def get_products(db: Session = Depends(get_db)) -> list[CatalogProductOut]:
    categories = build_menu(db)
    products: list[CatalogProductOut] = []
    for cat in categories:
        products.extend(cat.products)
    return products
