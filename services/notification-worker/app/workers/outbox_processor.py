"""
Consumidor de OUTBOX_EVENTS -> Telegram.

- Reclama UN evento a la vez (FIFO por `creado_en`) con SELECT ... FOR UPDATE SKIP LOCKED,
  lo entrega y hace commit antes de reclamar el siguiente: varios workers nunca duplican
  envíos y un fallo en el evento N no revierte los N-1 ya enviados.
- Cada intento queda en NOTIFICATION_ATTEMPTS (RETRYING / SENT / FAILED) sin el token del bot.
"""

from collections.abc import Callable
from dataclasses import dataclass
import logging
import time

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from _common.models import NotificationAttempt, OutboxEvent, utcnow

from ..clients.telegram_client import HttpPoster, TelegramClient, TelegramConfig
from ..services.outbox_message import format_outbox_message
from ..services.retry_policy import RETRYABLE_STATUS_CODES, backoff_delay

logger = logging.getLogger("ryva.outbox")

CHANNEL = "TELEGRAM"


@dataclass(frozen=True)
class _SendOutcome:
    sent: bool
    retryable: bool
    detail: str
    response: httpx.Response | None = None


def claim_next_event(db: Session) -> OutboxEvent | None:
    return db.scalar(
        select(OutboxEvent)
        .where(OutboxEvent.procesado_en.is_(None))
        .order_by(OutboxEvent.creado_en.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )


def _try_send(client: TelegramClient, text: str, reply_markup: dict | None) -> _SendOutcome:
    try:
        response = client.send_message(text, reply_markup)
    except httpx.HTTPError as exc:
        return _SendOutcome(False, True, f"Network error: {type(exc).__name__}: {exc}")
    except Exception as exc:  # noqa: BLE001 - cualquier fallo inesperado se registra como FAILED
        return _SendOutcome(False, False, f"Unexpected error: {type(exc).__name__}: {exc}")

    code = response.status_code
    if code == 200:
        return _SendOutcome(True, False, "HTTP 200 OK", response)
    if code in RETRYABLE_STATUS_CODES:
        return _SendOutcome(False, True, f"HTTP {code}", response)
    return _SendOutcome(False, False, f"HTTP {code}; non-retryable", response)


def deliver_event(
    db: Session,
    event: OutboxEvent,
    client: TelegramClient,
    *,
    max_retries: int,
    base_backoff: float,
    sleep_fn: Callable[[float], None],
) -> None:
    """Intenta entregar `event` hasta `max_retries` veces y lo marca procesado (SENT o FAILED)."""
    text, reply_markup = format_outbox_message(event)
    for attempt in range(1, max_retries + 1):
        outcome = _try_send(client, text, reply_markup)
        final = outcome.sent or not outcome.retryable or attempt == max_retries

        if outcome.sent:
            estado, detail = "SENT", outcome.detail
        elif final:
            suffix = "; max retries exhausted" if outcome.retryable else ""
            estado, detail = "FAILED", outcome.detail + suffix
        else:
            delay = backoff_delay(attempt, base_backoff, outcome.response)
            estado, detail = "RETRYING", f"{outcome.detail}; retry_in={delay:.2f}s"

        db.add(
            NotificationAttempt(
                event_id=event.id,
                canal=CHANNEL,
                estado=estado,
                detalle=client.redact(detail)[:500],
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
    http_client: HttpPoster | None = None,
) -> int:
    """Procesa hasta `batch_size` eventos pendientes. Devuelve cuántos quedaron procesados."""
    config = TelegramConfig.from_env()
    if config is None:
        logger.warning("Outbox en pausa: falta TELEGRAM_BOT_TOKEN o TELEGRAM_ADMIN_CHAT_ID")
        return 0

    own_http = http_client is None
    http = http_client or httpx.Client(timeout=5.0)
    client = TelegramClient(config, http)
    processed = 0
    try:
        while processed < batch_size:
            event = claim_next_event(db)
            if event is None:
                db.commit()
                break
            try:
                deliver_event(
                    db, event, client, max_retries=max_retries, base_backoff=base_backoff, sleep_fn=sleep_fn
                )
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("Error persistiendo la entrega del evento %s; se reintentará", event.id)
                break
            processed += 1
    finally:
        if own_http:
            http.close()
    return processed
