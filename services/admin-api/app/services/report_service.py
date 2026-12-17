"""Reporte operativo: pedidos por estado/origen y totales confirmados por método de pago."""

from decimal import Decimal

from sqlalchemy.orm import Session

from ..repositories import report_repository as repo
from ..schemas.reports import ReportPaymentMethodSummary, ReportSummaryOut

CENTS = Decimal("0.01")


def build_summary(db: Session) -> ReportSummaryOut:
    by_method = [
        ReportPaymentMethodSummary(metodo=metodo, total_confirmado=total.quantize(CENTS), cantidad=count)
        for metodo, total, count in repo.confirmed_totals_by_method(db)
    ]
    overall = sum((m.total_confirmado for m in by_method), Decimal("0.00"))
    return ReportSummaryOut(
        pedidos_por_estado=repo.count_orders_by_status(db),
        pedidos_por_origen=repo.count_orders_by_origin(db),
        totales_confirmados_por_metodo=by_method,
        total_confirmado_general=overall.quantize(CENTS),
    )
