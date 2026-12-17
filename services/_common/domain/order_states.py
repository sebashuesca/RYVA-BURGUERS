"""Máquina de estados del pedido (KDS: PENDING -> ACCEPTED -> PREPARING -> READY -> DELIVERED)."""

from .errors import InvalidTransitionError

ALLOWED_ORDER_TRANSITIONS: dict[str, frozenset[str]] = {
    "PENDING": frozenset({"ACCEPTED", "REJECTED", "CANCELLED"}),
    "ACCEPTED": frozenset({"PREPARING", "CANCELLED"}),
    "PREPARING": frozenset({"READY", "CANCELLED"}),
    "READY": frozenset({"DELIVERED", "CANCELLED"}),
    "DELIVERED": frozenset(),
    "REJECTED": frozenset(),
    "CANCELLED": frozenset(),
}


def validate_order_transition(current: str, target: str) -> None:
    """Lanza `InvalidTransitionError` si `current -> target` no está permitido."""
    if target not in ALLOWED_ORDER_TRANSITIONS.get(current, frozenset()):
        raise InvalidTransitionError(f"Transición de estado inválida: {current} -> {target}")
