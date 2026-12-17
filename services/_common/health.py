from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
import logging
import os
from fastapi import FastAPI, status
from fastapi.responses import JSONResponse
import pymysql
import redis

from .http_errors import register_domain_error_handlers
from .logging_config import configure_logging

logger = logging.getLogger("ryva.health")


def _check_mariadb() -> bool:
    """Verify MariaDB connectivity with environment-provided credentials."""
    host = os.getenv("MARIADB_HOST", "mariadb")
    port = int(os.getenv("MARIADB_PORT", "3306"))
    user = os.getenv("MYSQL_USER", "")
    password = os.getenv("MYSQL_PASSWORD", "")
    database = os.getenv("MYSQL_DATABASE", "")

    conn = pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        connect_timeout=3,
        read_timeout=3,
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return True
    finally:
        conn.close()


def _check_redis() -> bool:
    """Verify Redis connectivity with environment-provided credentials."""
    host = os.getenv("REDIS_HOST", "redis")
    port = int(os.getenv("REDIS_PORT", "6379"))
    password = os.getenv("REDIS_PASSWORD") or None

    client = redis.Redis(
        host=host,
        port=port,
        password=password,
        socket_connect_timeout=3,
        socket_timeout=3,
    )
    try:
        return bool(client.ping())
    finally:
        client.close()


def create_service_app(
    service_name: str,
    description: str,
    root_path: str = "",
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[None]] | None = None,
) -> FastAPI:
    """Create a FastAPI instance with standardized / and /health endpoints."""
    configure_logging()
    app = FastAPI(
        title=f"RYVA BURGERS · {service_name}",
        version="0.1.0",
        description=description,
        root_path=root_path,
        lifespan=lifespan,
    )

    register_domain_error_handlers(app)

    @app.get("/")
    def root() -> dict[str, str]:
        return {"service": service_name, "status": "running"}

    @app.get("/health")
    def health() -> JSONResponse:
        db_ok = False
        redis_ok = False
        try:
            db_ok = _check_mariadb()
        except Exception as exc:
            logger.warning("Health: MariaDB no disponible (%s)", type(exc).__name__)
            db_ok = False

        try:
            redis_ok = _check_redis()
        except Exception as exc:
            logger.warning("Health: Redis no disponible (%s)", type(exc).__name__)
            redis_ok = False

        overall_ok = db_ok and redis_ok
        payload = {
            "status": "healthy" if overall_ok else "degraded",
            "service": service_name,
            "mariadb": "ok" if db_ok else "unreachable",
            "redis": "ok" if redis_ok else "unreachable",
        }
        code = status.HTTP_200_OK if overall_ok else status.HTTP_503_SERVICE_UNAVAILABLE
        return JSONResponse(content=payload, status_code=code)

    return app
