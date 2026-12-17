"""Stream SSE de cambios de cocina (autenticado con Bearer; el cliente usa fetch + ReadableStream)."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from _common.models import User

from ..dependencies.auth import require_queue_viewer
from ..services.ticket_broadcaster import sse_events

router = APIRouter(tags=["kds"])


@router.get("/stream")
async def stream(request: Request, _user: User = Depends(require_queue_viewer)) -> StreamingResponse:
    return StreamingResponse(
        sse_events(request.app.state.broadcaster, request.is_disconnected),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
