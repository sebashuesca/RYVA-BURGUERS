"""Ejecuta comandos del operador de Telegram sobre pedidos web pendientes."""

import logging
from typing import Any

from sqlalchemy.orm import Session

from _common.domain.errors import DomainError
from _common.schemas import OrderOut
from _common.use_cases.order_transitions import accept_order, reject_order

from .telegram_update import parse_command, read_update
from .webhook_auth import is_authorized_operator

logger = logging.getLogger("ryva.telegram.webhook")

_ACTION_LABEL = {"approve": "approved", "reject": "rejected"}


def _not_ok(reason: str) -> dict[str, Any]:
    return {"ok": False, "reason": reason}


def handle_update(db: Session, update: dict[str, Any]) -> dict[str, Any]:
    """
    Devuelve siempre un dict para responder 200: los rechazos de negocio (operador no autorizado,
    comando inválido, Regla P0 TRANSFER, transición inválida) se informan con ok=false + reason.
    """
    try:
        parsed = read_update(update)
        if not is_authorized_operator(parsed.from_id, parsed.chat_id):
            logger.warning("Update de Telegram de operador no autorizado (from=%s)", parsed.from_id)
            return _not_ok("operator_not_authorized")
        command = parse_command(parsed.data)
        if command.action == "approve":
            # Regla P0: accept_order lanza TransferP0Violation para TRANSFER sin confirmar.
            order = accept_order(db, command.order_id, actor_user_id=None, actor_role="ADMIN")
        else:
            order = reject_order(db, command.order_id, actor_user_id=None)
    except DomainError as exc:
        logger.info("Comando de Telegram rechazado: %s", exc.code)
        return _not_ok(exc.code)

    return {
        "ok": True,
        "action": _ACTION_LABEL[command.action],
        "order": OrderOut.model_validate(order).model_dump(mode="json"),
    }
