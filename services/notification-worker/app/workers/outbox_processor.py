"""
Consumidor de OUTBOX_EVENTS -> NotificationSender (puerto; adaptador elegido por sender_factory).

- Reclama UN evento a la vez (FIFO por `creado_en`) con SELECT ... FOR UPDATE SKIP LOCKED,
  lo entrega y hace commit antes de reclamar el siguiente: varios workers nunca duplican
  envíos y un fallo en el evento N no revierte los N-1 ya enviados.
- Cada intento queda en NOTIFICATION_ATTEMPTS (RETRYING / SENT / FAILED) con el canal del
  adaptador y el detalle sin secretos.
"""

from collections.abc import Callable
import logging
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from _common.models import NotificationAttempt, OutboxEvent, utcnow

from ..clients.notification_sender import NotificationSender
from ..clients.sender_factory import build_sender_from_env
from ..services.outbox_message import format_outbox_message
from ..services.retry_policy import backoff_delay

logger = logging.getLogger("ryva.outbox")


def claim_next_event(db: Session) -> OutboxEvent | None:
    return db.scalar(
        select(OutboxEvent)
        .where(OutboxEvent.procesado_en.is_(None))
        .order_by(OutboxEvent.creado_en.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )


def deliver_event(
    db: Session,
    event: OutboxEvent,
    sender: NotificationSender,
    *,
    max_retries: int,
    base_backoff: float,
    sleep_fn: Callable[[float], None],
) -> None:
    """Intenta entregar `event` hasta `max_retries` veces y lo marca procesado (SENT o FAILED)."""
    text, reply_markup = format_outbox_message(event)
    for attempt in range(1, max_retries + 1):
        result = sender.send(text, reply_markup)
        final = result.sent or not result.retryable or attempt == max_retries

        if result.sent:
            estado, detail = "SENT", result.detail
        elif final:
            suffix = "; max retries exhausted" if result.retryable else ""
            estado, detail = "FAILED", result.detail + suffix
        else:
            delay = backoff_delay(attempt, base_backoff, result.retry_after)
            estado, detail = "RETRYING", f"{result.detail}; retry_in={delay:.2f}s"

        db.add(
            NotificationAttempt(
                event_id=event.id,
                canal=sender.channel,
                estado=estado,
                detalle=sender.redact(detail)[:500],
                fecha=utcnow(),
            )
        )
        if final:
            event.procesado_en = utcnow()
            return
        db.flush()
        sleep_fn(delay)


def process_outbox_batch(
    db: Session,
    *,
    batch_size: int = 10,
    max_retries: int = 3,
    base_backoff: float = 0.25,
    sleep_fn: Callable[[float], None] = time.sleep,
    sender: NotificationSender | None = None,
) -> int:
    """Procesa hasta `batch_size` eventos pendientes. Devuelve cuántos quedaron procesados."""
    owns_sender = sender is None
    active = sender if sender is not None else build_sender_from_env()
    if active is None:
        return 0  # Outbox en pausa (la fábrica ya registró el motivo).

    processed = 0
    try:
        while processed < batch_size:
            event = claim_next_event(db)
            if event is None:
                db.commit()
                break
            try:
                deliver_event(
                    db, event, active, max_retries=max_retries, base_backoff=base_backoff, sleep_fn=sleep_fn
                )
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("Error persistiendo la entrega del evento %s; se reintentará", event.id)
                break
            processed += 1
    finally:
        if owns_sender:
            active.close()
    return processed
