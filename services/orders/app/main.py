from _common.health import create_service_app

app = create_service_app(
    service_name="orders",
    description="Servicio de pedidos web/caja, pagos, validacion y estados.",
    root_path="/api/orders",
)
