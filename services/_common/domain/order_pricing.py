"""
Recálculo de precios y validación de modificadores, como función pura.

El cliente nunca fija precios: todo sale del catálogo recibido. Sin SQL ni HTTP; los
objetos solo necesitan los atributos de los Protocols (modelos ORM o dobles de prueba).
"""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol
import uuid

from .errors import InvalidCommandError, NotFoundError

CENTS = Decimal("0.01")


class _ModifierLike(Protocol):
    id: uuid.UUID
    group_id: uuid.UUID
    precio_extra: Decimal


class _ProductLike(Protocol):
    id: uuid.UUID
    nombre: str
    precio: Decimal
    disponible: bool
    modifier_groups: Sequence[Any]  # enlaces con `.group` (id, nombre, minimo, maximo, modifiers)


class _ItemLike(Protocol):
    product_id: uuid.UUID
    cantidad: int
    notas: str | None
    modifier_ids: Sequence[uuid.UUID]
    modifiers: Sequence[Any]  # objetos con `.modifier_id`


@dataclass(frozen=True)
class PricedItem:
    product: Any
    cantidad: int
    notas: str | None
    modifiers: list[Any]
    unit_total: Decimal


@dataclass(frozen=True)
class PricedOrder:
    total: Decimal
    items: list[PricedItem]


def _selected_modifier_ids(item: _ItemLike) -> list[uuid.UUID]:
    merged = list(item.modifier_ids) + [m.modifier_id for m in item.modifiers]
    if len(merged) != len(set(merged)):
        raise InvalidCommandError("No se permiten modificadores duplicados en un mismo item")
    return merged


def _price_item(item: _ItemLike, products: Mapping[uuid.UUID, _ProductLike]) -> PricedItem:
    product = products.get(item.product_id)
    if product is None:
        raise NotFoundError(f"Producto no encontrado: {item.product_id}")
    if not product.disponible:
        raise InvalidCommandError(f"El producto '{product.nombre}' no está disponible")

    selected_ids = _selected_modifier_ids(item)
    groups = [link.group for link in product.modifier_groups]
    offered: dict[uuid.UUID, _ModifierLike] = {m.id: m for g in groups for m in g.modifiers}

    chosen: list[_ModifierLike] = []
    per_group: Counter[uuid.UUID] = Counter()
    for mod_id in selected_ids:
        modifier = offered.get(mod_id)
        if modifier is None:
            raise InvalidCommandError(f"Modificador {mod_id} no válido para el producto '{product.nombre}'")
        chosen.append(modifier)
        per_group[modifier.group_id] += 1

    for group in groups:
        count = per_group.get(group.id, 0)
        if not group.minimo <= count <= group.maximo:
            raise InvalidCommandError(
                f"El grupo '{group.nombre}' del producto '{product.nombre}' requiere entre "
                f"{group.minimo} y {group.maximo} opciones (recibidas: {count})"
            )

    extras = sum((m.precio_extra for m in chosen), Decimal("0.00"))
    unit_total = (product.precio + extras).quantize(CENTS)
    return PricedItem(product=product, cantidad=item.cantidad, notas=item.notas, modifiers=chosen, unit_total=unit_total)


def price_items(items: Iterable[_ItemLike], products: Mapping[uuid.UUID, _ProductLike]) -> PricedOrder:
    priced = [_price_item(item, products) for item in items]
    total = sum(((p.unit_total * p.cantidad).quantize(CENTS) for p in priced), Decimal("0.00"))
    return PricedOrder(total=total.quantize(CENTS), items=priced)
