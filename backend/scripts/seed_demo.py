"""
Seeder idempotente de roles base y catálogo demo de RYVA BURGERS (bloqueado en production).

    python backend/scripts/seed_demo.py                         # roles + catálogo
    python backend/scripts/seed_demo.py --dev-users             # + cuentas dev nuevas (credenciales una vez)
    python backend/scripts/seed_demo.py --reset-dev-passwords   # regenera las contraseñas dev
"""

import argparse
from decimal import Decimal
import os
from pathlib import Path
import sys
from typing import TextIO

# Asegura resolución de `_common` tanto desde raíz del repo como dentro de /app
_HERE = Path(__file__).resolve()
_REPO_ROOT = _HERE.parents[2]
_SERVICES_DIR = _REPO_ROOT / "services"
for _candidate in (str(_REPO_ROOT), str(_SERVICES_DIR)):
    if Path(_candidate).exists() and _candidate not in sys.path:
        sys.path.insert(0, _candidate)

from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from _common.db import script_session_factory  # noqa: E402
from _common.models import (  # noqa: E402
    Category,
    Modifier,
    ModifierGroup,
    Product,
    ProductModifierGroup,
    Role,
)

from backend.scripts.credentials_output import print_credentials  # noqa: E402
from backend.scripts.dev_accounts import issue_dev_credentials  # noqa: E402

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


def seed_demo_data(db: Session) -> dict[str, int]:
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

    db.commit()

    return {
        "ROLES": db.scalar(select(func.count(Role.id))) or 0,
        "CATEGORIES": db.scalar(select(func.count(Category.id))) or 0,
        "PRODUCTS": db.scalar(select(func.count(Product.id))) or 0,
        "MODIFIER_GROUPS": db.scalar(select(func.count(ModifierGroup.id))) or 0,
        "MODIFIERS": db.scalar(select(func.count(Modifier.id))) or 0,
    }


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Siembra roles y catálogo demo (bloqueado en production).")
    parser.add_argument("--dev-users", action="store_true", help="crea las cuentas dev que falten e imprime sus credenciales una vez")
    parser.add_argument("--reset-dev-passwords", action="store_true", help="regenera e imprime las contraseñas de las cuentas dev")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, session_factory=None, out: TextIO | None = None) -> int:
    args = _parse_args(argv)
    ensure_not_production()  # antes de abrir sesión: en production no se toca nada
    out = out or sys.stdout
    env_flag = os.getenv("SEED_DEV_USERS", "").strip().lower() in {"1", "true", "yes"}
    with (session_factory or script_session_factory())() as db:
        counts = seed_demo_data(db)
        credentials = (
            issue_dev_credentials(db, reset=args.reset_dev_passwords)
            if args.dev_users or args.reset_dev_passwords or env_flag
            else []
        )
    print(f"seed_demo completado: {counts}", file=out)
    print_credentials(credentials, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())