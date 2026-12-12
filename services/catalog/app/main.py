from _common.health import create_service_app

app = create_service_app(
    service_name="catalog",
    description="Servicio de catalogo, categorias, productos, recetas e insumos.",
    root_path="/api/catalog",
)
