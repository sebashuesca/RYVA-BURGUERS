"""Ciclo de vida del KDS: broadcaster SSE + suscriptor Redis en un hilo propio."""

import asyncio
from contextlib import asynccontextmanager
import logging
import os
import threading

from fastapi import FastAPI

from ..services.ticket_broadcaster import TicketBroadcaster
from .kitchen_subscriber import run_kitchen_subscriber

logger = logging.getLogger("ryva.kitchen.lifespan")


def _subscriber_enabled() -> bool:
    return os.getenv("ENABLE_KITCHEN_SUBSCRIBER", "true").strip().lower() in {"1", "true", "yes"}


@asynccontextmanager
async def kitchen_lifespan(app: FastAPI):
    broadcaster = TicketBroadcaster()
    broadcaster.bind_loop(asyncio.get_running_loop())
    app.state.broadcaster = broadcaster

    stop_event = threading.Event()
    thread: threading.Thread | None = None
    if _subscriber_enabled():
        thread = threading.Thread(
            target=run_kitchen_subscriber, args=(stop_event, broadcaster), name="kitchen-subscriber", daemon=True
        )
        thread.start()
    try:
        yield
    finally:
        stop_event.set()
        if thread is not None:
            await asyncio.to_thread(thread.join, 5.0)
            if thread.is_alive():
                logger.warning("El suscriptor de cocina no terminó en 5s")
