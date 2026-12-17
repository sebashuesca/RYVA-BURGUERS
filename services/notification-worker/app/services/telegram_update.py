"""Lectura de updates de Telegram (callback_query de botones o mensaje de texto)."""

from dataclasses import dataclass
from typing import Any, Literal
import uuid

from _common.domain.errors import InvalidCommandError

Action = Literal["approve", "reject"]
SUPPORTED_ACTIONS: frozenset[str] = frozenset({"approve", "reject"})


@dataclass(frozen=True)
class TelegramUpdate:
    from_id: str
    chat_id: str
    data: str


@dataclass(frozen=True)
class TelegramCommand:
    action: Action
    order_id: uuid.UUID


def read_update(update: dict[str, Any]) -> TelegramUpdate:
    """Extrae remitente, chat y datos. Lanza InvalidCommandError si no es callback ni mensaje."""
    if isinstance(update.get("callback_query"), dict):
        callback = update["callback_query"]
        from_id = str((callback.get("from") or {}).get("id", ""))
        chat_id = str(((callback.get("message") or {}).get("chat") or {}).get("id", from_id))
        return TelegramUpdate(from_id=from_id, chat_id=chat_id, data=str(callback.get("data", "")))
    if isinstance(update.get("message"), dict):
        message = update["message"]
        return TelegramUpdate(
            from_id=str((message.get("from") or {}).get("id", "")),
            chat_id=str((message.get("chat") or {}).get("id", "")),
            data=str(message.get("text", "")).strip(),
        )
    raise InvalidCommandError("Update de Telegram no soportado")


def parse_command(data: str) -> TelegramCommand:
    """'<approve|reject>:<order_uuid>' (también acepta '/approve:<uuid>')."""
    action, sep, raw_id = data.partition(":")
    action = action.strip().lower().lstrip("/")
    if not sep or action not in SUPPORTED_ACTIONS:
        raise InvalidCommandError("Acción inválida; se esperaba '<approve|reject>:<order_uuid>'")
    try:
        order_id = uuid.UUID(raw_id.strip())
    except ValueError as exc:
        raise InvalidCommandError("Identificador de pedido inválido") from exc
    return TelegramCommand(action=action, order_id=order_id)  # type: ignore[arg-type]
