"""Regla de negocio del webhook: solo el operador autorizado, en su propio chat, decide pedidos."""

import os


def is_authorized_operator(from_id: str, chat_id: str) -> bool:
    admin_chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
    return bool(admin_chat_id) and from_id == admin_chat_id and chat_id == admin_chat_id
