"""Rutas de reportes operativos."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from _common.db import get_db

from ..dependencies.auth import require_admin
from ..schemas.reports import ReportSummaryOut
from ..services.report_service import build_summary

router = APIRouter(tags=["admin: reportes"], dependencies=[Depends(require_admin)])


@router.get("/reports/summary", response_model=ReportSummaryOut)
def operational_report(db: Session = Depends(get_db)) -> ReportSummaryOut:
    return build_summary(db)
