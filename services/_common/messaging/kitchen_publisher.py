"""Publicación de comandas aceptadas en el canal Redis de cocina (KDS)."""

import json
import logging
from typing import Any

import redis

from ..models import Order
from .redis_client import get_redis_client

__all__ = ["KITCHEN_CHANNEL", "build_kitchen_payload", "get_redis_client", "safe_publish_kitchen_order"]

logger = logging.getLogger("ryva.kitchen_publisher")

KITCHEN_CHANNEL = "ryva:kitchen:orders"


def build_kitchen_payload(order: Order) -> dict[str, Any]:
    return {
        "order_id": str(order.id),
        "origen": order.origen,
        "estado": order.estado,
        "total": str(order.total),
        "tiempo_estimado": order.tiempo_estimado,
        "items": [
            {
                "product_id": str(item.product_id),
                "nombre": item.nombre_snapshot,
                "cantidad": item.cantidad,
                "notas": item.notas,
            }
            for item in (order.items or [])
        ],
    }


def safe_publish_kitchen_order(order: Order) -> bool:
    """
    Publica la comanda en cocina. Si Redis falla, registra un warning y devuelve False:
    el pedido ya está persistido y la API pública/POS no debe fallar por la mensajería.
    """
    try:
        client = get_redis_client()
        try:
            client.publish(KITCHEN_CHANNEL, json.dumps(build_kitchen_payload(order)))
        finally:
            client.close()
        return True
    except (redis.RedisError, OSError) as exc:
        logger.warning(
            "No se pudo publicar la comanda del pedido %s en cocina: %s", order.id, type(exc).__name__
        )
        return False
