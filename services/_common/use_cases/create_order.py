"""
Caso de uso: alta atómica de un pedido.

Orquesta idempotencia -> catálogo (repositorio) -> precios (dominio) -> regla de entrada
(dominio) -> persistencia en una transacción (pedido, items, pago, historial y, si requiere
aprobación, evento ORDER_CREATED en el outbox) -> comanda a cocina solo si la regla lo permite.
"""

import secrets
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..domain.order_access import hash_tracking_token
from ..domain.order_entry import EntryDecision, decide_entry
from ..domain.order_pricing import PricedOrder, price_items
from ..messaging.kitchen_publisher import safe_publish_kitchen_order
from ..models import Order, OrderItem, OrderItemModifier, OrderStatusHistory, OutboxEvent, Payment, utcnow
from ..repositories.order_repository import load_order_by_idempotency, load_order_full
from ..repositories.product_repository import load_products_for_order
from ..schemas import OrderCreateIn


def _persist(
    db: Session,
    payload: OrderCreateIn,
    priced: PricedOrder,
    decision: EntryDecision,
    *,
    actor_user_id: uuid.UUID | None,
    origen: str,
    tracking_token_hash: str,
) -> Order:
    now = utcnow()
    order = Order(
        user_id=actor_user_id,
        origen=origen,
        estado=decision.order_status,
        total=priced.total,
        tiempo_estimado=payload.tiempo_estimado,
        idempotency_key=payload.idempotency_key,
        tracking_token_hash=tracking_token_hash,
    )
    db.add(order)
    db.flush()

    for line in priced.items:
        order_item = OrderItem(
            order_id=order.id,
            product_id=line.product.id,
            nombre_snapshot=line.product.nombre,
            precio_snapshot=line.product.precio,
            cantidad=line.cantidad,
            notas=line.notas,
        )
        db.add(order_item)
        db.flush()
        for modifier in line.modifiers:
            db.add(OrderItemModifier(order_item_id=order_item.id, modifier_id=modifier.id, precio_snapshot=modifier.precio_extra))

    confirmed = decision.payment_status == "CONFIRMED"
    db.add(
        Payment(
            order_id=order.id,
            metodo=payload.payment_method,
            estado=decision.payment_status,
            monto=priced.total,
            confirmado_por=actor_user_id if confirmed else None,
            confirmado_en=now if confirmed else None,
        )
    )
    db.add(
        OrderStatusHistory(
            order_id=order.id, estado_anterior=None, estado_nuevo=decision.order_status, actor_id=actor_user_id, fecha=now
        )
    )
    if decision.alert_admin:
        db.add(
            OutboxEvent(
                order_id=order.id,
                evento="ORDER_CREATED",
                payload={
                    "order_id": str(order.id),
                    "origen": order.origen,
                    "estado": order.estado,
                    "total": str(priced.total),
                    "payment_method": payload.payment_method,
                },
                procesado_en=None,
            )
        )
    return order


def _reissue_tracking_token(db: Session, order: Order) -> str:
    """Rota el token de seguimiento de un pedido existente; el token en claro solo vuelve al llamador."""
    tracking_token = secrets.token_urlsafe(24)
    order.tracking_token_hash = hash_tracking_token(tracking_token)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise
    return tracking_token


def create_order(
    db: Session,
    payload: OrderCreateIn,
    *,
    actor_user_id: uuid.UUID | None = None,
    direct_pos: bool = False,
) -> tuple[Order, bool, str | None]:
    """
    Devuelve `(pedido, creado_ahora, token_de_seguimiento)`. Un reintento con la misma
    `idempotency_key` no duplica el pedido, ni el outbox, ni la comanda: solo reemite el token
    (el anterior deja de valer), para que un cliente que perdió el 201 recupere el acceso.
    Solo se guarda el hash del token.
    """
    existing = load_order_by_idempotency(db, payload.idempotency_key)
    if existing:
        return existing, False, _reissue_tracking_token(db, existing)

    products = load_products_for_order(db, (item.product_id for item in payload.items))
    priced = price_items(payload.items, products)
    decision = decide_entry(direct_pos=direct_pos, payment_method=payload.payment_method)
    origen = "POS" if direct_pos else payload.origen
    tracking_token = secrets.token_urlsafe(24)

    order = _persist(
        db,
        payload,
        priced,
        decision,
        actor_user_id=actor_user_id,
        origen=origen,
        tracking_token_hash=hash_tracking_token(tracking_token),
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raced = load_order_by_idempotency(db, payload.idempotency_key)
        if raced:
            return raced, False, _reissue_tracking_token(db, raced)
        raise

    loaded = load_order_full(db, order.id)
    assert loaded is not None
    if decision.publish_to_kitchen:
        safe_publish_kitchen_order(loaded)
    return loaded, True, tracking_token
