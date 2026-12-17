from _common.health import create_service_app

from .lifespan import identity_lifespan
from .routers import auth

app = create_service_app(
    service_name="identity",
    description="Servicio de autenticacion, usuarios y roles (JWT/Argon2id).",
    root_path="/api/identity",
    lifespan=identity_lifespan,
)
app.include_router(auth.router)
