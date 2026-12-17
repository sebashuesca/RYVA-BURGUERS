"""
Suscriptor Redis del canal de cocina con reconexión y backoff exponencial.

Logs limpios: una línea WARNING por caída de Redis (sin traceback), una INFO al
(re)conectar, traceback solo ante errores inesperados. Nunca `except: pass`.
"""

from collections.abc import Callable
import json
import logging
import threading
from typing import Any, Protocol

import redis

from _common.messaging.kitchen_publisher import KITCHEN_CHANNEL, get_redis_client

logger = logging.getLogger("ryva.kitchen.subscriber")


class _EventSink(Protocol):
    def publish(self, event: dict[str, Any]) -> None: ...


def next_backoff(current: float, base: float, maximum: float) -> float:
    return min(maximum, max(base, current * 2))


def _handle_message(message: dict[str, Any], sink: _EventSink) -> None:
    try:
        event = json.loads(message["data"])
    except (TypeError, ValueError):
        logger.warning("Mensaje de cocina descartado: JSON inválido (%r)", str(message.get("data"))[:80])
        return
    if not isinstance(event, dict) or "order_id" not in event:
        logger.warning("Mensaje de cocina descartado: sin order_id")
        return
    sink.publish(event)


def _consume(client: redis.Redis, stop_event: threading.Event, sink: _EventSink, on_connected: Callable[[], None]) -> None:
    pubsub = client.pubsub(ignore_subscribe_messages=True)
    try:
        pubsub.subscribe(KITCHEN_CHANNEL)
        on_connected()
        while not stop_event.is_set():
            message = pubsub.get_message(timeout=1.0)
            if message and message.get("type") == "message":
                _handle_message(message, sink)
    finally:
        pubsub.close()


def run_kitchen_subscriber(
    stop_event: threading.Event,
    sink: _EventSink,
    client_factory: Callable[[], redis.Redis] = get_redis_client,
    *,
    base_backoff: float = 0.5,
    max_backoff: float = 10.0,
    wait_fn: Callable[[float], Any] | None = None,
) -> None:
    """Bucle bloqueante (correr en un hilo). Termina cuando `stop_event` se activa."""
    wait = wait_fn or stop_event.wait
    delay = 0.0
    state = {"connected_once": False}

    def on_connected() -> None:
        nonlocal delay
        delay = 0.0
        verb = "Reconectado" if state["connected_once"] else "Suscrito"
        state["connected_once"] = True
        logger.info("%s al canal %s", verb, KITCHEN_CHANNEL)

    while not stop_event.is_set():
        client = None
        try:
            client = client_factory()
            _consume(client, stop_event, sink, on_connected)
        except (redis.RedisError, OSError) as exc:
            delay = next_backoff(delay, base_backoff, max_backoff)
            logger.warning("Redis no disponible (%s); reintento en %.1fs", type(exc).__name__, delay)
            wait(delay)
        except Exception:
            delay = next_backoff(delay, base_backoff, max_backoff)
            logger.exception("Error inesperado en el suscriptor de cocina; reintento en %.1fs", delay)
            wait(delay)
        finally:
            if client is not None:
                try:
                    client.close()
                except (redis.RedisError, OSError) as exc:
                    logger.debug("Cierre de cliente Redis fallido: %s", type(exc).__name__)
    logger.info("Suscriptor de cocina detenido")
