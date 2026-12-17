"""Día 6, Tarea 1: recálculo de precios y validación de modificadores como función pura (sin BD)."""

from decimal import Decimal
from types import SimpleNamespace as NS
import uuid

import pytest

from _common.domain.errors import InvalidCommandError, NotFoundError
from _common.domain.order_pricing import price_items


def _group(nombre, minimo, maximo, *mods):
    gid = uuid.uuid4()
    modifiers = [NS(id=uuid.uuid4(), group_id=gid, nombre=n, precio_extra=Decimal(p)) for n, p in mods]
    return NS(id=gid, nombre=nombre, minimo=minimo, maximo=maximo, modifiers=modifiers)


@pytest.fixture()
def menu():
    termino = _group("Termino de carne", 1, 1, ("Termino medio", "0.00"), ("Bien cocida", "0.00"))
    extras = _group("Extras", 0, 2, ("Tocino", "28.00"), ("Queso", "22.00"), ("Guacamole", "25.00"))
    papas = _group("Acompanamiento", 1, 1, ("Papas", "0.00"))
    burger = NS(
        id=uuid.uuid4(),
        nombre="RYVA Clasica",
        precio=Decimal("125.00"),
        disponible=True,
        modifier_groups=[NS(group=termino), NS(group=extras)],
    )
    return NS(burger=burger, termino=termino, extras=extras, papas=papas, products={burger.id: burger})


def _item(product, *mods, cantidad=1, notas=None, via_objects=()):
    return NS(
        product_id=product.id,
        cantidad=cantidad,
        notas=notas,
        modifier_ids=[m.id for m in mods],
        modifiers=[NS(modifier_id=m.id) for m in via_objects],
    )


def test_totals_include_extras_times_quantity(menu):
    medio, tocino, queso = menu.termino.modifiers[0], menu.extras.modifiers[0], menu.extras.modifiers[1]

    priced = price_items([_item(menu.burger, medio, tocino, cantidad=2), _item(menu.burger, medio, via_objects=[queso], notas="sin cebolla")], menu.products)

    assert priced.total == Decimal("453.00")  # (125+28)*2 + (125+22)
    first, second = priced.items
    assert (first.product, first.cantidad, first.modifiers) == (menu.burger, 2, [medio, tocino])
    assert (second.notas, second.modifiers) == ("sin cebolla", [medio, queso])


def test_unknown_product(menu):
    missing = NS(id=uuid.uuid4())
    with pytest.raises(NotFoundError, match=f"^Producto no encontrado: {missing.id}$"):
        price_items([_item(missing)], menu.products)


def test_unavailable_product(menu):
    menu.burger.disponible = False
    with pytest.raises(InvalidCommandError, match="^El producto 'RYVA Clasica' no está disponible$"):
        price_items([_item(menu.burger, menu.termino.modifiers[0])], menu.products)


def test_duplicate_modifier_across_fields(menu):
    medio = menu.termino.modifiers[0]
    with pytest.raises(InvalidCommandError, match="^No se permiten modificadores duplicados en un mismo item$"):
        price_items([_item(menu.burger, medio, via_objects=[medio])], menu.products)


def test_modifier_not_offered_by_product(menu):
    papas = menu.papas.modifiers[0]
    with pytest.raises(InvalidCommandError, match=f"^Modificador {papas.id} no válido para el producto 'RYVA Clasica'$"):
        price_items([_item(menu.burger, menu.termino.modifiers[0], papas)], menu.products)


@pytest.mark.parametrize(
    "pick, expected",
    [
        (lambda m: [], "El grupo 'Termino de carne' del producto 'RYVA Clasica' requiere entre 1 y 1 opciones (recibidas: 0)"),
        (lambda m: m.termino.modifiers, "El grupo 'Termino de carne' del producto 'RYVA Clasica' requiere entre 1 y 1 opciones (recibidas: 2)"),
        (lambda m: [m.termino.modifiers[0], *m.extras.modifiers], "El grupo 'Extras' del producto 'RYVA Clasica' requiere entre 0 y 2 opciones (recibidas: 3)"),
    ],
)
def test_group_ranges(menu, pick, expected):
    with pytest.raises(InvalidCommandError) as exc:
        price_items([_item(menu.burger, *pick(menu))], menu.products)
    assert str(exc.value) == expected
