import importlib.util
import os
from pathlib import Path
import sys
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[1]
SERVICES_DIR = REPO_ROOT / "services"

for path_entry in (str(REPO_ROOT), str(SERVICES_DIR)):
    if path_entry not in sys.path:
        sys.path.insert(0, path_entry)

TEST_DB_NAME = os.getenv("RYVA_TEST_DATABASE", "ryva_burgers_test")
assert TEST_DB_NAME.endswith("_test"), "La suite de pruebas solo puede operar sobre una base *_test"

# Sobrescribe MYSQL_DATABASE antes de importar _common.db para aislar por completo las pruebas.
os.environ["MYSQL_DATABASE"] = TEST_DB_NAME
os.environ.setdefault("ENVIRONMENT", "development")

from _common import models  # noqa: E402, F401
from _common.db import Base, get_db  # noqa: E402


def _load_service_app(service_folder: str):
    """Carga app.main de un microservicio evitando colisiones del paquete 'app' en sys.modules."""
    service_root = SERVICES_DIR / service_folder
    main_file = service_root / "app" / "main.py"
    module_name = f"ryva_test_{service_folder.replace('-', '_')}_main"
    spec = importlib.util.spec_from_file_location(module_name, main_file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.app


@pytest.fixture(scope="session")
def test_engine():
    url = URL.create(
        "mysql+pymysql",
        username=os.environ["MYSQL_USER"],
        password=os.environ["MYSQL_PASSWORD"],
        host=os.getenv("MARIADB_HOST", "mariadb"),
        port=int(os.getenv("MARIADB_PORT", "3306")),
        database=TEST_DB_NAME,
        query={"charset": "utf8mb4"},
    )
    engine = create_engine(url, pool_pre_ping=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def db_session(test_engine):
    SessionTesting = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    with test_engine.begin() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
        conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))

    with SessionTesting() as session:
        yield session


@pytest.fixture()
def apps(test_engine):
    SessionTesting = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)

    def _override_get_db():
        with SessionTesting() as session:
            yield session

    identity_app = _load_service_app("identity")
    catalog_app = _load_service_app("catalog")
    orders_app = _load_service_app("orders")
    admin_app = _load_service_app("admin-api")

    for svc_app in (identity_app, catalog_app, orders_app, admin_app):
        svc_app.dependency_overrides[get_db] = _override_get_db

    return {
        "identity": TestClient(identity_app),
        "catalog": TestClient(catalog_app),
        "orders": TestClient(orders_app),
        "admin": TestClient(admin_app),
    }
