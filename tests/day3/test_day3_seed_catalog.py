"""Día 3: seed idempotente y menú público del catálogo."""

from decimal import Decimal

import pytest

from backend.scripts.seed_demo import seed_demo_data

def test_seed_demo_idempotency_and_production_guard(db_session, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(RuntimeError, match="production"):
        seed_demo_data(db_session)

    monkeypatch.setenv("ENVIRONMENT", "development")
    first = seed_demo_data(db_session)
    second = seed_demo_data(db_session)

    assert first == second
    assert first["ROLES"] == 3
    assert first["CATEGORIES"] == 3
    assert first["PRODUCTS"] == 7
    assert first["MODIFIER_GROUPS"] == 4
    assert first["MODIFIERS"] == 10


def test_catalog_public_menu_returns_ordered_categories_and_modifier_rules(db_session, apps):
    seed_demo_data(db_session)
    resp = apps["catalog"].get("/menu")
    assert resp.status_code == 200
    data = resp.json()

    assert [cat["nombre"] for cat in data] == ["Hamburguesas", "Combos", "Bebidas"]
    clasica = next(p for p in data[0]["products"] if p["nombre"] == "RYVA Clasica")
    assert Decimal(clasica["precio"]) == Decimal("125.00")
    groups = {g["nombre"]: g for g in clasica["modifier_groups"]}
    assert groups["Termino de carne"]["minimo"] == 1
    assert groups["Termino de carne"]["maximo"] == 1
    assert groups["Extras de burger"]["minimo"] == 0
    assert groups["Extras de burger"]["maximo"] == 3
