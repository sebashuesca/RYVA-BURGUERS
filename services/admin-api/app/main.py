from _common.health import create_service_app

from .routers import catalog, modifiers, orders_payments, reports, users

app = create_service_app(
    service_name="admin-api",
    description="API administrativa protegida por RBAC (ADMIN) para catalogo, usuarios, pagos y reportes.",
    root_path="/api/admin",
)
for module in (catalog, modifiers, users, orders_payments, reports):
    app.include_router(module.router)
