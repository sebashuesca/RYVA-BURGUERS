"""Adaptador simulado: recorre el outbox completo sin ninguna llamada HTTP externa."""

import logging
from typing import Any

from .notification_sender import SendResult

logger = logging.getLogger("ryva.notifications.simulator")


class SimulatedSender:
    channel = "TELEGRAM_SIMULATED"

    def send(self, text: str, reply_markup: dict[str, Any] | None) -> SendResult:
        buttons = [b["callback_data"] for row in (reply_markup or {}).get("inline_keyboard", []) for b in row]
        logger.info("SIMULATED Telegram -> %s | botones=%s", text.replace("\n", " | "), buttons or "ninguno")
        return SendResult(sent=True, retryable=False, detail="SIMULATED: entregado sin HTTP")

    def redact(self, text: str) -> str:
        return text

    def close(self) -> None:
        return None
