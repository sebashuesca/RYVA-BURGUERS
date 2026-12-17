"""Adaptador Telegram Bot API (sendMessage) del puerto NotificationSender."""

from dataclasses import dataclass
import logging
import os
from typing import Any, Protocol

import httpx

from .notification_sender import SendResult

logger = logging.getLogger("ryva.notifications.telegram")

RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


class HttpPoster(Protocol):
    def post(self, url: str, json: dict[str, Any]) -> httpx.Response: ...


@dataclass(frozen=True)
class TelegramConfig:
    base_url: str
    bot_token: str
    admin_chat_id: str

    @classmethod
    def from_env(cls) -> "TelegramConfig | None":
        """Devuelve None si falta el token o el chat del operador."""
        bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
        if not bot_token or not admin_chat_id:
            return None
        base_url = os.getenv("TELEGRAM_API_BASE_URL", "https://api.telegram.org").strip().rstrip("/")
        return cls(base_url=base_url, bot_token=bot_token, admin_chat_id=admin_chat_id)


def retry_after_seconds(response: httpx.Response) -> float:
    """Lee `Retry-After` (cabecera) o `parameters.retry_after` (cuerpo) de un 429."""
    header = response.headers.get("Retry-After")
    if header:
        try:
            return max(0.0, float(header))
        except ValueError:
            logger.warning("Retry-After no numérico (%r); se usa el cuerpo de la respuesta", header[:32])
    try:
        return max(0.0, float(response.json()["parameters"]["retry_after"]))
    except (ValueError, KeyError, TypeError):
        return 0.0


class TelegramBotSender:
    channel = "TELEGRAM"

    def __init__(self, config: TelegramConfig, http: HttpPoster | None = None) -> None:
        self._config = config
        self._owns_http = http is None
        self._http: HttpPoster = http if http is not None else httpx.Client(timeout=5.0)

    def send(self, text: str, reply_markup: dict[str, Any] | None) -> SendResult:
        body: dict[str, Any] = {"chat_id": self._config.admin_chat_id, "text": text}
        if reply_markup is not None:
            body["reply_markup"] = reply_markup
        url = f"{self._config.base_url}/bot{self._config.bot_token}/sendMessage"
        try:
            response = self._http.post(url, json=body)
        except httpx.HTTPError as exc:
            return SendResult(False, True, f"Network error: {type(exc).__name__}: {exc}")
        except Exception as exc:  # noqa: BLE001 - cualquier fallo inesperado queda como FAILED
            detail = self.redact(f"Unexpected error: {type(exc).__name__}: {exc}")
            logger.error("Fallo inesperado enviando a Telegram: %s", detail)
            return SendResult(False, False, detail)

        code = response.status_code
        if code == 200:
            return SendResult(True, False, "HTTP 200 OK")
        if code in RETRYABLE_STATUS_CODES:
            retry_after = retry_after_seconds(response) if code == 429 else 0.0
            return SendResult(False, True, f"HTTP {code}", retry_after)
        return SendResult(False, False, f"HTTP {code}; non-retryable")

    def redact(self, text: str) -> str:
        """Elimina el token del bot de cualquier texto antes de persistirlo o loguearlo."""
        return text.replace(self._config.bot_token, "[REDACTED]")

    def close(self) -> None:
        if self._owns_http and isinstance(self._http, httpx.Client):
            self._http.close()
