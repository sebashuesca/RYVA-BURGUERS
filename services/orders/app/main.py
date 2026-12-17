from _common.health import create_service_app

from .routers import public_orders, staff_orders

app = create_service_app(
    service_name="orders",
    description="Servicio de pedidos web/POS, validacion de modificadores, precios e idempotencia.",
    root_path="/api/orders",
)
app.include_router(public_orders.router)
app.include_router(staff_orders.router)
