"""Contratos HTTP de reportes operativos (solo Admin API)."""

from decimal import Decimal

from pydantic import BaseModel


class ReportPaymentMethodSummary(BaseModel):
    metodo: str
    total_confirmado: Decimal
    cantidad: int


class ReportSummaryOut(BaseModel):
    pedidos_por_estado: dict[str, int]
    pedidos_por_origen: dict[str, int]
    totales_confirmados_por_metodo: list[ReportPaymentMethodSummary]
    total_confirmado_general: Decimal
