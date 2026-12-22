import os
from collections.abc import Generator
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .env import positive_float_env

DEFAULT_CONNECT_TIMEOUT_SECONDS = 5.0
# Mayor que la espera de la revalidación del KDS (5 s) y menor que su periodo (60 s). No afecta a
# Alembic (alembic/env.py crea su propio engine) ni a los scripts (`script_session_factory`).
DEFAULT_READ_TIMEOUT_SECONDS = 10.0


class Base(DeclarativeBase):
    """Base declarativa compartida para los 14 modelos de RYVA BURGERS."""


def get_database_url() -> URL | str:
    """Construye la URL de MariaDB exclusivamente desde variables de entorno."""
    explicit_url = os.getenv("DATABASE_URL")
    if explicit_url:
        return explicit_url
    return URL.create(
        "mysql+pymysql",
        username=os.environ["MYSQL_USER"],
        password=os.environ["MYSQL_PASSWORD"],
        host=os.getenv("MARIADB_HOST", "mariadb"),
        port=int(os.getenv("MARIADB_PORT", "3306")),
        database=os.environ["MYSQL_DATABASE"],
        query={"charset": "utf8mb4"},
    )


def db_connect_args(url: URL | str, *, bounded_io: bool = True) -> dict:
    """
    Argumentos del driver. Abrir el socket siempre tiene límite; con `bounded_io` también cada lectura y
    escritura (incluido el saludo inicial), para que una BD colgada no retenga hilos sin fin.
    """
    if str(url).startswith("sqlite"):
        return {"check_same_thread": False}
    args = {"connect_timeout": positive_float_env("DB_CONNECT_TIMEOUT_SECONDS", DEFAULT_CONNECT_TIMEOUT_SECONDS)}
    if bounded_io:
        io_timeout = positive_float_env("DB_READ_TIMEOUT_SECONDS", DEFAULT_READ_TIMEOUT_SECONDS)
        args.update(read_timeout=io_timeout, write_timeout=io_timeout)
    return args


def create_db_engine(*, bounded_io: bool = True):
    url = get_database_url()
    return create_engine(url, pool_pre_ping=True, connect_args=db_connect_args(url, bounded_io=bounded_io))


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def script_session_factory() -> sessionmaker[Session]:
    """Sesiones para `backend/scripts` (admin-api): sin límite de lectura, sus sentencias pueden ser largas."""
    return sessionmaker(bind=create_db_engine(bounded_io=False), autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as db:
        yield db
