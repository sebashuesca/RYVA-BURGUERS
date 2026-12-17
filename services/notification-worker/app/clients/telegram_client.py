"""Cliente HTTP mínimo de Telegram Bot API (sendMessage). Toda la config sale del entorno."""

from dataclasses import dataclass
import os
from typing import Any, Protocol

import httpx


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


class TelegramClient:
    def __init__(self, config: TelegramConfig, http: HttpPoster) -> None:
        self._config = config
        self._http = http

    def send_message(self, text: str, reply_markup: dict[str, Any] | None = None) -> httpx.Response:
        body: dict[str, Any] = {"chat_id": self._config.admin_chat_id, "text": text}
        if reply_markup is not None:
            body["reply_markup"] = reply_markup
        url = f"{self._config.base_url}/bot{self._config.bot_token}/sendMessage"
        return self._http.post(url, json=body)

    def redact(self, text: str) -> str:
        """Elimina el token del bot de cualquier texto antes de persistirlo o loguearlo."""
        return text.replace(self._config.bot_token, "[REDACTED]")
