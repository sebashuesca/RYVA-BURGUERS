"""Autenticación del webhook: secret token de Telegram y operador autorizado."""

import hmac
import os

from fastapi import Header, HTTPException, status


def verify_webhook_secret(
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> None:
    """
    Dependencia FastAPI. Solo estas fallas devuelven no-2xx: la petición no viene de nuestro
    webhook registrado, así que Telegram nunca entra en bucle de reintentos por ellas.
    """
    expected = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if not expected:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Webhook secret no configurado")
    if not x_telegram_bot_api_secret_token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Falta cabecera X-Telegram-Bot-Api-Secret-Token")
    if not hmac.compare_digest(x_telegram_bot_api_secret_token.encode(), expected.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Secret token de webhook inválido")


def is_authorized_operator(from_id: str, chat_id: str) -> bool:
    admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
    return bool(admin_chat_id) and from_id == admin_chat_id and chat_id == admin_chat_id
