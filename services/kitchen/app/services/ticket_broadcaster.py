"""Reparto en memoria de eventos de cocina a los clientes SSE conectados."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
import json
import logging
import math
import threading
import time
from typing import Any

logger = logging.getLogger("ryva.kitchen.broadcaster")


class TicketBroadcaster:
    """
    `publish` es seguro desde cualquier hilo (el suscriptor de Redis corre en uno propio):
    reenvía al event loop, que reparte a cada cola de cliente sin bloquear.
    Un cliente lento pierde eventos (con warning) en vez de frenar a los demás.
    """

    def __init__(self, max_queue: int = 100) -> None:
        self._max_queue = max_queue
        self._subscribers: set[asyncio.Queue] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=self._max_queue)
        with self._lock:
            self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        with self._lock:
            self._subscribers.discard(queue)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def publish(self, event: dict[str, Any]) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        loop.call_soon_threadsafe(self._fanout, event)

    def _fanout(self, event: dict[str, Any]) -> None:
        with self._lock:
            subscribers = list(self._subscribers)
        for queue in subscribers:
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                logger.warning("Cliente KDS lento: se descarta el evento del pedido %s", event.get("order_id"))


def format_sse(event: dict[str, Any]) -> str:
    return f"event: ticket\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"


REVOKED_EVENT = "event: revoked\ndata: {}\n\n"


async def _check_authorization(still_authorized: Callable[[], Awaitable[bool]], timeout: float) -> bool | None:
    """`True`/`False` según la sesión; `None` si no se pudo saber (error o más de `timeout` segundos)."""
    try:
        return await asyncio.wait_for(still_authorized(), timeout=timeout)
    except Exception as exc:  # incluye asyncio.TimeoutError
        logger.warning("No se pudo revalidar la sesión del stream KDS (%s); se reintenta", type(exc).__name__)
        return None


async def sse_events(
    broadcaster: TicketBroadcaster,
    is_disconnected: Callable[[], Awaitable[bool]],
    heartbeat_seconds: float = 15.0,
    *,
    still_authorized: Callable[[], Awaitable[bool]] | None = None,
    revalidate_seconds: float = 60.0,
    revalidate_timeout: float = 5.0,
    max_failed_checks: int = 3,
) -> AsyncIterator[str]:
    """
    Stream SSE: un evento por cambio de cocina y un comentario `: ping` en los silencios.
    Con `still_authorized`, revalida la sesión cada `revalidate_seconds` (fluyan eventos o no)
    y, si fue revocada, emite `event: revoked` y termina. Cada revalidación espera como mucho
    `revalidate_timeout`; si falla, el stream sigue (fail-open), pero tras `max_failed_checks`
    fallos seguidos termina sin `revoked`: el cliente reconecta y se autentica de nuevo.
    """
    queue = broadcaster.subscribe()
    now = time.monotonic
    next_ping = now() + heartbeat_seconds
    next_check = now() + revalidate_seconds if still_authorized is not None else math.inf
    failed_checks = 0
    try:
        yield ": conectado\n\n"
        while not await is_disconnected():
            if now() >= next_check:
                verdict = await _check_authorization(still_authorized, revalidate_timeout)
                if verdict is False:
                    yield REVOKED_EVENT
                    return
                failed_checks = failed_checks + 1 if verdict is None else 0
                if failed_checks >= max_failed_checks:
                    logger.warning("Stream KDS cerrado tras %d revalidaciones fallidas seguidas", failed_checks)
                    return
                next_check = now() + revalidate_seconds
            try:
                timeout = max(0.0, min(next_ping, next_check) - now())
                event = await asyncio.wait_for(queue.get(), timeout=timeout)
            except asyncio.TimeoutError:
                if now() >= next_ping:
                    yield ": ping\n\n"
                    next_ping = now() + heartbeat_seconds
                continue
            yield format_sse(event)
            next_ping = now() + heartbeat_seconds
    finally:
        broadcaster.unsubscribe(queue)
