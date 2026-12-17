from _common.health import create_service_app

from .routers import menu

app = create_service_app(
    service_name="catalog",
    description="Servicio de catalogo publico, categorias, productos y modificadores.",
    root_path="/api/catalog",
)
app.include_router(menu.router)
