from _common.health import create_service_app

app = create_service_app(
    service_name="notification-worker",
    description="Worker y endpoint de salud para notificaciones (outbox / Telegram).",
    root_path="/api/notifications",
)
