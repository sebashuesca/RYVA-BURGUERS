"""Contratos HTTP de la bandeja de pagos y pedidos (solo Admin API)."""

from typing import Literal

from pydantic import BaseModel

from _common.schemas import OrderOut, PaymentOut

__all__ = ["OrderOut", "PaymentDecisionIn", "PaymentOut"]


class PaymentDecisionIn(BaseModel):
    target_order_status: Literal["ACCEPTED", "PREPARING"] | None = None
