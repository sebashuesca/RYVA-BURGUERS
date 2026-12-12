from _common.health import create_service_app

app = create_service_app(
    service_name="admin-api",
    description="API administrativa para catalogo, inventario, usuarios y reportes.",
    root_path="/api/admin",
)
