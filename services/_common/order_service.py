from collections import Counter
from decimal import Decimal
import uuid
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from .models import (
    Category,
    Modifier,
    ModifierGroup,
    Order,
    OrderItem,
    OrderItemModifier,
    OrderStatusHistory,
    OutboxEvent,
    Payment,
    Product,
    ProductModifierGroup,
    utcnow,
)
from .messaging.kitchen_publisher import safe_publish_kitchen_order
from .repositories.order_repository import load_order_by_idempotency, load_order_full
from .schemas import (
    CatalogCategoryOut,
    CatalogModifierGroupOut,
    CatalogModifierOut,
    CatalogProductOut,
    OrderCreateIn,
)


def list_public_catalog(db: Session) -> list[CatalogCategoryOut]:
    """Devuelve categorías activas ordenadas con productos disponibles y grupos de modificadores."""
    categories = db.scalars(
        select(Category)
        .where(Category.activo.is_(True))
        .order_by(Category.orden.asc(), Category.nombre.asc())
    ).all()

    products = db.scalars(
        select(Product)
        .options(
            selectinload(Product.modifier_groups)
            .selectinload(ProductModifierGroup.group)
            .selectinload(ModifierGroup.modifiers)
        )
        .where(Product.disponible.is_(True))
        .order_by(Product.nombre.asc())
    ).all()

    products_by_cat: dict[uuid.UUID, list[CatalogProductOut]] = {}
    for prod in products:
        groups_out = []
        for link in sorted(prod.modifier_groups, key=lambda g: g.group.nombre):
            grp = link.group
            mods_out = [
                CatalogModifierOut.model_validate(m)
                for m in sorted(grp.modifiers, key=lambda x: x.nombre)
            ]
            groups_out.append(
                CatalogModifierGroupOut(
                    id=grp.id,
                    nombre=grp.nombre,
                    minimo=grp.minimo,
                    maximo=grp.maximo,
                    modifiers=mods_out,
                )
            )
        products_by_cat.setdefault(prod.category_id, []).append(
            CatalogProductOut(
                id=prod.id,
                nombre=prod.nombre,
                precio=prod.precio,
                disponible=prod.disponible,
                modifier_groups=groups_out,
            )
        )

    return [
        CatalogCategoryOut(
            id=cat.id,
            nombre=cat.nombre,
            orden=cat.orden,
            products=products_by_cat.get(cat.id, []),
        )
        for cat in categories
    ]


__all__ = [
    "create_order_tx",
    "list_public_catalog",
    "load_order_by_idempotency",
    "load_order_full",
]


def _merge_modifier_ids(item_in) -> list[uuid.UUID]:
    merged = list(item_in.modifier_ids) + [m.modifier_id for m in item_in.modifiers]
    if len(merged) != len(set(merged)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No se permiten modificadores duplicados en un mismo item",
        )
    return merged


def create_order_tx(
    db: Session,
    payload: OrderCreateIn,
    actor_user_id: uuid.UUID | None = None,
    direct_pos: bool = False,
) -> tuple[Order, bool]:
    """
    Crea un pedido completo en una sola transacción:
    - Idempotencia por `idempotency_key`
    - Validación `minimo <= seleccionados <= maximo` por grupo de modificadores
    - Recálculo estricto de precios y snapshots desde MariaDB
    - Persistencia atómica en ORDERS, ORDER_ITEMS, ORDER_ITEM_MODIFIERS, PAYMENTS,
      ORDER_STATUS_HISTORY y OUTBOX_EVENTS (todo pedido que requiere aprobación).
    - Si `direct_pos=True` (Flujo B /posprivate) con CASH/LOCAL_CARD, persiste directo en
      ACCEPTED, omite la aprobación de Telegram y publica la comanda en Redis Pub/Sub de cocina.
    - Un POS con TRANSFER queda PENDING (pago PENDING) y alerta por outbox, igual que el web,
      hasta que el ADMIN confirme la transferencia.
    Retorna `(order, created_now)`.
    """
    existing = load_order_by_idempotency(db, payload.idempotency_key)
    if existing:
        return existing, False

    product_ids = list({item.product_id for item in payload.items})
    products = db.scalars(
        select(Product)
        .options(
            selectinload(Product.modifier_groups)
            .selectinload(ProductModifierGroup.group)
            .selectinload(ModifierGroup.modifiers)
        )
        .where(Product.id.in_(product_ids))
    ).all()
    products_map = {p.id: p for p in products}

    order_total = Decimal("0.00")
    prepared_items: list[tuple[Product, int, str | None, list[Modifier]]] = []

    for item_in in payload.items:
        product = products_map.get(item_in.product_id)
        if not product:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Producto no encontrado: {item_in.product_id}",
            )
        if not product.disponible:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"El producto '{product.nombre}' no está disponible",
            )

        selected_mod_ids = _merge_modifier_ids(item_in)

        allowed_groups: dict[uuid.UUID, ModifierGroup] = {
            link.group.id: link.group for link in product.modifier_groups
        }
        allowed_modifiers: dict[uuid.UUID, Modifier] = {}
        for grp in allowed_groups.values():
            for mod in grp.modifiers:
                allowed_modifiers[mod.id] = mod

        chosen_modifiers: list[Modifier] = []
        group_counts: Counter[uuid.UUID] = Counter()
        for mod_id in selected_mod_ids:
            mod = allowed_modifiers.get(mod_id)
            if not mod:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Modificador {mod_id} no válido para el producto '{product.nombre}'",
                )
            chosen_modifiers.append(mod)
            group_counts[mod.group_id] += 1

        for grp_id, grp in allowed_groups.items():
            selected_count = group_counts.get(grp_id, 0)
            if selected_count < grp.minimo or selected_count > grp.maximo:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"El grupo '{grp.nombre}' del producto '{product.nombre}' requiere entre "
                        f"{grp.minimo} y {grp.maximo} opciones (recibidas: {selected_count})"
                    ),
                )

        extras_total = sum((m.precio_extra for m in chosen_modifiers), Decimal("0.00"))
        unit_total = (product.precio + extras_total).quantize(Decimal("0.01"))
        order_total += (unit_total * item_in.cantidad).quantize(Decimal("0.01"))
        prepared_items.append((product, item_in.cantidad, item_in.notas, chosen_modifiers))

    order_total = order_total.quantize(Decimal("0.01"))
    now = utcnow()

    # Solo POS autenticado con cobro presencial (CASH/LOCAL_CARD) entra directo a cocina.
    # TRANSFER (web o POS) queda PENDING hasta la confirmación bancaria del ADMIN (Regla P0).
    direct_entry = direct_pos and payload.payment_method in ("CASH", "LOCAL_CARD")
    initial_status = "ACCEPTED" if direct_entry else "PENDING"
    order = Order(
        user_id=actor_user_id,
        origen="POS" if direct_pos else payload.origen,
        estado=initial_status,
        total=order_total,
        tiempo_estimado=payload.tiempo_estimado,
        idempotency_key=payload.idempotency_key,
    )
    db.add(order)
    db.flush()

    for product, cantidad, notas, chosen_modifiers in prepared_items:
        order_item = OrderItem(
            order_id=order.id,
            product_id=product.id,
            nombre_snapshot=product.nombre,
            precio_snapshot=product.precio,
            cantidad=cantidad,
            notas=notas,
        )
        db.add(order_item)
        db.flush()

        for mod in chosen_modifiers:
            db.add(
                OrderItemModifier(
                    order_item_id=order_item.id,
                    modifier_id=mod.id,
                    precio_snapshot=mod.precio_extra,
                )
            )

    payment_status = "CONFIRMED" if direct_entry else "PENDING"
    db.add(
        Payment(
            order_id=order.id,
            metodo=payload.payment_method,
            estado=payment_status,
            monto=order_total,
            confirmado_por=actor_user_id if payment_status == "CONFIRMED" else None,
            confirmado_en=now if payment_status == "CONFIRMED" else None,
        )
    )
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            estado_anterior=None,
            estado_nuevo=initial_status,
            actor_id=actor_user_id,
            fecha=now,
        )
    )
    if not direct_entry:
        db.add(
            OutboxEvent(
                order_id=order.id,
                evento="ORDER_CREATED",
                payload={
                    "order_id": str(order.id),
                    "origen": order.origen,
                    "estado": order.estado,
                    "total": str(order_total),
                    "payment_method": payload.payment_method,
                },
                procesado_en=None,
            )
        )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing_race = load_order_by_idempotency(db, payload.idempotency_key)
        if existing_race:
            return existing_race, False
        raise

    loaded = load_order_full(db, order.id)
    assert loaded is not None
    if direct_entry:
        # Web y TRANSFER esperan aprobación; solo el cobro presencial del POS va directo a cocina.
        safe_publish_kitchen_order(loaded)
    return loaded, True
