"""Idempotent demo catalog and base roles seeder for RYVA BURGERS."""

from decimal import Decimal
import os
from pathlib import Path
import secrets
import sys

# Asegura resolución de `_common` tanto desde raíz del repo como dentro de /app
_HERE = Path(__file__).resolve()
_REPO_ROOT = _HERE.parents[2]
_SERVICES_DIR = _REPO_ROOT / "services"
for _candidate in (str(_REPO_ROOT), str(_SERVICES_DIR)):
    if Path(_candidate).exists() and _candidate not in sys.path:
        sys.path.insert(0, _candidate)

from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from _common.auth import hash_password  # noqa: E402
from _common.db import SessionLocal  # noqa: E402
from _common.models import (  # noqa: E402
    Category,
    Modifier,
    ModifierGroup,
    Product,
    ProductModifierGroup,
    Role,
    User,
)

BASE_ROLES = ("ADMIN", "CASHIER", "KITCHEN")

DEMO_CATALOG = {
    "categories": [
        {"nombre": "Hamburguesas", "orden": 1, "activo": True},
        {"nombre": "Combos", "orden": 2, "activo": True},
        {"nombre": "Bebidas", "orden": 3, "activo": True},
    ],
    "modifier_groups": [
        {
            "nombre": "Termino de carne",
            "minimo": 1,
            "maximo": 1,
            "modifiers": [
                {"nombre": "Termino medio", "precio_extra": Decimal("0.00")},
                {"nombre": "Bien cocida", "precio_extra": Decimal("0.00")},
            ],
        },
        {
            "nombre": "Extras de burger",
            "minimo": 0,
            "maximo": 3,
            "modifiers": [
                {"nombre": "Tocino ahumado", "precio_extra": Decimal("28.00")},
                {"nombre": "Doble queso cheddar", "precio_extra": Decimal("22.00")},
                {"nombre": "Carne extra", "precio_extra": Decimal("45.00")},
                {"nombre": "Guacamole", "precio_extra": Decimal("25.00")},
            ],
        },
        {
            "nombre": "Acompanamiento de combo",
            "minimo": 1,
            "maximo": 1,
            "modifiers": [
                {"nombre": "Papas francesas", "precio_extra": Decimal("0.00")},
                {"nombre": "Aros de cebolla", "precio_extra": Decimal("18.00")},
            ],
        },
        {
            "nombre": "Tamano de bebida",
            "minimo": 1,
            "maximo": 1,
            "modifiers": [
                {"nombre": "Mediana 400ml", "precio_extra": Decimal("0.00")},
                {"nombre": "Grande 600ml", "precio_extra": Decimal("15.00")},
            ],
        },
    ],
    "products": [
        {
            "category": "Hamburguesas",
            "nombre": "RYVA Clasica",
            "precio": Decimal("125.00"),
            "groups": ["Termino de carne", "Extras de burger"],
        },
        {
            "category": "Hamburguesas",
            "nombre": "RYVA Doble Bacon",
            "precio": Decimal("169.00"),
            "groups": ["Termino de carne", "Extras de burger"],
        },
        {
            "category": "Hamburguesas",
            "nombre": "RYVA Crispy Chicken",
            "precio": Decimal("139.00"),
            "groups": ["Extras de burger"],
        },
        {
            "category": "Combos",
            "nombre": "Combo RYVA Clasica",
            "precio": Decimal("175.00"),
            "groups": [
                "Termino de carne",
                "Extras de burger",
                "Acompanamiento de combo",
                "Tamano de bebida",
            ],
        },
        {
            "category": "Combos",
            "nombre": "Combo RYVA Doble",
            "precio": Decimal("219.00"),
            "groups": [
                "Termino de carne",
                "Extras de burger",
                "Acompanamiento de combo",
                "Tamano de bebida",
            ],
        },
        {
            "category": "Bebidas",
            "nombre": "Limonada Mineral",
            "precio": Decimal("45.00"),
            "groups": ["Tamano de bebida"],
        },
        {
            "category": "Bebidas",
            "nombre": "Malteada Vainilla",
            "precio": Decimal("69.00"),
            "groups": ["Tamano de bebida"],
        },
    ],
}


def ensure_not_production() -> None:
    """Bloquea cualquier ejecución de seed_demo en entorno production."""
    env_val = (os.getenv("ENVIRONMENT") or os.getenv("APP_ENV") or "development").strip().lower()
    if env_val == "production":
        raise RuntimeError("seed_demo está bloqueado cuando ENVIRONMENT=production")


def seed_demo_data(db: Session, seed_dev_users: bool = False) -> dict[str, int]:
    """Inserta de forma idempotente roles base y catálogo demo de RYVA Burgers."""
    ensure_not_production()

    roles_map: dict[str, Role] = {}
    for role_name in BASE_ROLES:
        role = db.scalar(select(Role).where(Role.nombre == role_name))
        if not role:
            role = Role(nombre=role_name)
            db.add(role)
            db.flush()
        roles_map[role_name] = role

    categories_map: dict[str, Category] = {}
    for cat_data in DEMO_CATALOG["categories"]:
        cat = db.scalar(select(Category).where(Category.nombre == cat_data["nombre"]))
        if not cat:
            cat = Category(**cat_data)
            db.add(cat)
            db.flush()
        categories_map[cat.nombre] = cat

    groups_map: dict[str, ModifierGroup] = {}
    for grp_data in DEMO_CATALOG["modifier_groups"]:
        grp = db.scalar(select(ModifierGroup).where(ModifierGroup.nombre == grp_data["nombre"]))
        if not grp:
            grp = ModifierGroup(
                nombre=grp_data["nombre"],
                minimo=grp_data["minimo"],
                maximo=grp_data["maximo"],
            )
            db.add(grp)
            db.flush()
        groups_map[grp.nombre] = grp

        for mod_data in grp_data["modifiers"]:
            mod = db.scalar(
                select(Modifier).where(
                    Modifier.group_id == grp.id,
                    Modifier.nombre == mod_data["nombre"],
                )
            )
            if not mod:
                db.add(
                    Modifier(
                        group_id=grp.id,
                        nombre=mod_data["nombre"],
                        precio_extra=mod_data["precio_extra"],
                    )
                )

    db.flush()

    for prod_data in DEMO_CATALOG["products"]:
        cat = categories_map[prod_data["category"]]
        product = db.scalar(
            select(Product).where(
                Product.category_id == cat.id,
                Product.nombre == prod_data["nombre"],
            )
        )
        if not product:
            product = Product(
                category_id=cat.id,
                nombre=prod_data["nombre"],
                precio=prod_data["precio"],
                disponible=True,
            )
            db.add(product)
            db.flush()

        for grp_name in prod_data["groups"]:
            grp = groups_map[grp_name]
            link = db.scalar(
                select(ProductModifierGroup).where(
                    ProductModifierGroup.product_id == product.id,
                    ProductModifierGroup.group_id == grp.id,
                )
            )
            if not link:
                db.add(ProductModifierGroup(product_id=product.id, group_id=grp.id))

    if seed_dev_users:
        dev_accounts = [
            ("ADMIN", "Admin Dev", "admin.dev@ryva-burgers.com"),
            ("CASHIER", "Caja Dev", "caja.dev@ryva-burgers.com"),
            ("KITCHEN", "Cocina Dev", "cocina.dev@ryva-burgers.com"),
        ]
        for role_name, display_name, email in dev_accounts:
            existing_user = db.scalar(select(User).where(User.correo == email))
            if not existing_user:
                ephemeral_password = secrets.token_urlsafe(24)
                db.add(
                    User(
                        role_id=roles_map[role_name].id,
                        nombre=display_name,
                        correo=email,
                        password_hash=hash_password(ephemeral_password),
                        activo=True,
                        must_change_password=True,
                    )
                )

    db.commit()

    return {
        "ROLES": db.scalar(select(func.count(Role.id))) or 0,
        "CATEGORIES": db.scalar(select(func.count(Category.id))) or 0,
        "PRODUCTS": db.scalar(select(func.count(Product.id))) or 0,
        "MODIFIER_GROUPS": db.scalar(select(func.count(ModifierGroup.id))) or 0,
        "MODIFIERS": db.scalar(select(func.count(Modifier.id))) or 0,
    }


def main() -> None:
    seed_users_flag = os.getenv("SEED_DEV_USERS", "").strip().lower() in {"1", "true", "yes"}
    with SessionLocal() as db:
        counts = seed_demo_data(db, seed_dev_users=seed_users_flag)
    print(f"seed_demo completado: {counts}")


if __name__ == "__main__":
    main()
