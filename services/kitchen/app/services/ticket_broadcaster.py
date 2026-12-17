"""Reparto en memoria de eventos de cocina a los clientes SSE conectados."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
import json
import logging
import threading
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


async def sse_events(
    broadcaster: TicketBroadcaster,
    is_disconnected: Callable[[], Awaitable[bool]],
    heartbeat_seconds: float = 15.0,
) -> AsyncIterator[str]:
    """Stream SSE: un evento por cambio de cocina y un comentario `: ping` en los silencios."""
    queue = broadcaster.subscribe()
    try:
        yield ": conectado\n\n"
        while not await is_disconnected():
            try:
                event = await asyncio.wait_for(queue.get(), timeout=heartbeat_seconds)
            except asyncio.TimeoutError:
                yield ": ping\n\n"
                continue
            yield format_sse(event)
    finally:
        broadcaster.unsubscribe(queue)
