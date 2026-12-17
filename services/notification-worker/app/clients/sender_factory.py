"""Composición: elige el adaptador de NotificationSender según NOTIFICATION_MODE."""

import logging
import os

from .notification_sender import NotificationSender
from .simulated_sender import SimulatedSender
from .telegram_client import TelegramBotSender, TelegramConfig

logger = logging.getLogger("ryva.notifications")

DEFAULT_MODE = "telegram"


def build_sender_from_env() -> NotificationSender | None:
    """
    - `simulator` → SimulatedSender (no requiere token).
    - `telegram` o variable ausente → TelegramBotSender si hay token y chat; si no, None.
    - Cualquier otro valor → None + warning.
    None significa "outbox en pausa": los eventos quedan pendientes, nunca FAILED.
    """
    mode = (os.getenv("NOTIFICATION_MODE") or DEFAULT_MODE).strip().lower()
    if mode == "simulator":
        return SimulatedSender()
    if mode == "telegram":
        config = TelegramConfig.from_env()
        if config is None:
            logger.warning("Outbox en pausa: modo telegram sin TELEGRAM_BOT_TOKEN o TELEGRAM_ADMIN_CHAT_ID")
            return None
        return TelegramBotSender(config)
    logger.warning("Outbox en pausa: NOTIFICATION_MODE=%r no soportado (use 'telegram' o 'simulator')", mode)
    return None
