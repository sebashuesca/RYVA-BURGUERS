"""Regla crítica P0 de pagos por transferencia."""

from collections.abc import Iterable
from typing import Protocol

from .errors import TransferP0Violation


class _PaymentLike(Protocol):
    metodo: str
    estado: str


def ensure_transfer_p0_guard(payments: Iterable[_PaymentLike]) -> None:
    """
    Un pedido con pago TRANSFER en PENDING o DECLARED jamás pasa a ACCEPTED por Telegram
    ni por endpoints de personal: solo la confirmación de un ADMIN en Admin API
    (`POST /payments/{id}/confirm`) lo habilita, y esa ruta no invoca este guard.
    """
    for payment in payments:
        if payment.metodo == "TRANSFER" and payment.estado != "CONFIRMED":
            raise TransferP0Violation(
                "Regla P0: un pedido TRANSFER con pago no confirmado solo puede aceptarse "
                "tras la confirmación explícita de un ADMIN en Admin API"
            )
