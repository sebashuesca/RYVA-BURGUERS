from _common.health import create_service_app

app = create_service_app(
    service_name="identity",
    description="Servicio de autenticacion, usuarios y roles (JWT/Argon2).",
    root_path="/api/identity",
)
