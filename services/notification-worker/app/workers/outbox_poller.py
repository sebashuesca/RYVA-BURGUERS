"""Bucle en segundo plano que drena el outbox. Un ciclo fallido se registra y nunca detiene el bucle."""

import asyncio
from contextlib import asynccontextmanager
import logging
import os

from fastapi import FastAPI

from _common.db import SessionLocal

from .outbox_processor import process_outbox_batch

logger = logging.getLogger("ryva.outbox.poller")


def _run_once() -> int:
    with SessionLocal() as db:
        return process_outbox_batch(db)


async def run_outbox_poller(stop_event: asyncio.Event, interval: float) -> None:
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(_run_once)
        except Exception:
            logger.exception("Fallo en el ciclo del outbox poller; se reintenta en %.1fs", interval)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue


def _poller_enabled() -> bool:
    return os.getenv("ENABLE_OUTBOX_POLLER", "true").strip().lower() in {"1", "true", "yes"}


@asynccontextmanager
async def outbox_lifespan(_app: FastAPI):
    stop_event = asyncio.Event()
    task = None
    if _poller_enabled():
        interval = float(os.getenv("OUTBOX_POLL_INTERVAL_SECONDS", "2.0"))
        task = asyncio.create_task(run_outbox_poller(stop_event, interval))
    try:
        yield
    finally:
        stop_event.set()
        if task is not None:
            await asyncio.wait_for(task, timeout=10)
