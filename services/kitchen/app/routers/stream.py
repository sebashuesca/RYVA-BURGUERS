"""Stream SSE de cambios de cocina (autenticado con Bearer; el cliente usa fetch + ReadableStream)."""

import logging
import math
import os

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from _common.auth import get_bearer_token
from _common.models import User

from ..dependencies.auth import QUEUE_VIEWER_ROLES, require_queue_viewer
from ..services.stream_authorizer import make_stream_authorizer
from ..services.ticket_broadcaster import sse_events

router = APIRouter(tags=["kds"])
logger = logging.getLogger("ryva.kitchen.stream")

DEFAULT_REVALIDATE_SECONDS = 60.0
DEFAULT_REVALIDATE_TIMEOUT_SECONDS = 5.0


def _positive_float_env(name: str, default: float) -> float:
    """Número finito > 0 de la variable `name`; si falta o no vale, `default` (con warning si no vale)."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        logger.warning("%s inválido (%r); se usa %g", name, raw, default)
        return default
    return value


def stream_revalidate_seconds() -> float:
    """Cada cuánto el stream revalida la sesión (`KDS_STREAM_REVALIDATE_SECONDS`, por defecto 60)."""
    return _positive_float_env("KDS_STREAM_REVALIDATE_SECONDS", DEFAULT_REVALIDATE_SECONDS)


def stream_revalidate_timeout_seconds() -> float:
    """Espera máxima de cada revalidación (`KDS_STREAM_REVALIDATE_TIMEOUT_SECONDS`, por defecto 5)."""
    return _positive_float_env("KDS_STREAM_REVALIDATE_TIMEOUT_SECONDS", DEFAULT_REVALIDATE_TIMEOUT_SECONDS)


@router.get("/stream")
async def stream(
    request: Request,
    _user: User = Depends(require_queue_viewer),
    raw_token: str = Depends(get_bearer_token),
) -> StreamingResponse:
    return StreamingResponse(
        sse_events(
            request.app.state.broadcaster,
            request.is_disconnected,
            still_authorized=make_stream_authorizer(raw_token, QUEUE_VIEWER_ROLES),
            revalidate_seconds=stream_revalidate_seconds(),
            revalidate_timeout=stream_revalidate_timeout_seconds(),
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
