"""
Regla de entrada a cocina (NO negociable), como función pura:

- Web público (cualquier método): PENDING + alerta al operador; nunca directo a cocina.
- /posprivate autenticado con CASH/LOCAL_CARD: ACCEPTED, pago CONFIRMED y comanda a cocina.
- TRANSFER (web o POS): PENDING hasta la confirmación bancaria del ADMIN (Regla P0).
"""

from dataclasses import dataclass

from .errors import InvalidCommandError, WebOrderRequiresAdmin

PAYMENT_METHODS = frozenset({"CASH", "LOCAL_CARD", "TRANSFER"})
IN_PERSON_METHODS = frozenset({"CASH", "LOCAL_CARD"})


@dataclass(frozen=True)
class EntryDecision:
    order_status: str
    payment_status: str
    alert_admin: bool
    publish_to_kitchen: bool


_PENDING_APPROVAL = EntryDecision("PENDING", "PENDING", alert_admin=True, publish_to_kitchen=False)
_DIRECT_TO_KITCHEN = EntryDecision("ACCEPTED", "CONFIRMED", alert_admin=False, publish_to_kitchen=True)


def ensure_web_accept_by_admin(origen: str, actor_role: str | None) -> None:
    """Un pedido web público solo lo acepta el ADMIN (Telegram actúa con rol ADMIN)."""
    if origen == "WEB" and actor_role != "ADMIN":
        raise WebOrderRequiresAdmin("Solo el ADMIN puede aceptar pedidos web públicos")


def decide_entry(*, direct_pos: bool, payment_method: str) -> EntryDecision:
    if payment_method not in PAYMENT_METHODS:
        raise InvalidCommandError(f"Método de pago no soportado: {payment_method}")
    if direct_pos and payment_method in IN_PERSON_METHODS:
        return _DIRECT_TO_KITCHEN
    return _PENDING_APPROVAL
