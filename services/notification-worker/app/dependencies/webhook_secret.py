"""Dependencia HTTP: verificación del secret token del webhook de Telegram."""

import hmac
import os

from fastapi import Header, HTTPException, status


def verify_webhook_secret(
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
) -> None:
    """
    Solo estas fallas devuelven no-2xx (503/401/403): la petición no viene de nuestro
    webhook registrado, así que Telegram nunca entra en bucle de reintentos por ellas.
    Los bloqueos de negocio responden 200 con `ok: false` en el router.
    """
    expected = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if not expected:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Webhook secret no configurado")
    if not x_telegram_bot_api_secret_token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Falta cabecera X-Telegram-Bot-Api-Secret-Token")
    if not hmac.compare_digest(x_telegram_bot_api_secret_token.encode(), expected.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Secret token de webhook inválido")
