"""Helpers para leer el canal Redis de cocina sin falsos negativos."""

import json
import time
from typing import Any

from redis.client import PubSub


def wait_for_kitchen_order(pubsub: PubSub, order_id: str, timeout: float = 2.0) -> dict[str, Any] | None:
    """
    Espera el mensaje de cocina de `order_id`.
    `get_message()` devuelve None al consumir la confirmación de suscripción, por eso se itera
    hasta el plazo en lugar de leer una sola vez. Ignora mensajes de otros pedidos.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        msg = pubsub.get_message(timeout=0.1)
        if not msg or msg.get("type") != "message":
            continue
        data = json.loads(msg["data"])
        if data.get("order_id") == order_id:
            return data
    return None


def force_attempt_ttl(client: Any, seconds: int, prefix: str = "ryva:login:fail:") -> int:
    """Fija el TTL de todos los contadores de intentos de login; devuelve cuántos tocó."""
    keys = list(client.scan_iter(match=prefix + "*"))
    for key in keys:
        client.expire(key, seconds)
    return len(keys)


def count_kitchen_messages(pubsub: PubSub, order_id: str, window: float = 0.5) -> int:
    """Cuenta los mensajes de cocina de `order_id` recibidos durante `window` segundos."""
    deadline = time.monotonic() + window
    count = 0
    while time.monotonic() < deadline:
        msg = pubsub.get_message(timeout=0.05)
        if msg and msg.get("type") == "message" and json.loads(msg["data"]).get("order_id") == order_id:
            count += 1
    return count
