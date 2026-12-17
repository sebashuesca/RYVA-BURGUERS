"""Endpoint HTTP del webhook de Telegram (solo transporte; la lógica vive en services/)."""

from typing import Any

from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from _common.db import get_db

from ..services.telegram_actions import handle_update
from ..dependencies.webhook_secret import verify_webhook_secret

router = APIRouter(tags=["telegram"])


@router.post("/webhook/telegram", dependencies=[Depends(verify_webhook_secret)])
def telegram_webhook(
    update: dict[str, Any] = Body(...),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return handle_update(db, update)
