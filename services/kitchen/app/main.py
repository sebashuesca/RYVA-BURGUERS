from _common.health import create_service_app

app = create_service_app(
    service_name="kitchen",
    description="Servicio de cola de cocina y preparacion de pedidos.",
    root_path="/api/kitchen",
)
