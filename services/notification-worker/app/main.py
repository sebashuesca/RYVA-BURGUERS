from _common.health import create_service_app

from .routers import telegram_webhook
from .workers.outbox_poller import outbox_lifespan

app = create_service_app(
    service_name="notification-worker",
    description="Worker Outbox -> Telegram y webhook de aprobación con blindaje P0.",
    root_path="/api/notifications",
    lifespan=outbox_lifespan,
)
app.include_router(telegram_webhook.router)
