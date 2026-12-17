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
    """Carga app.main de un microservicio como paquete aislado para evitar colisiones en sys.modules."""
    service_root = SERVICES_DIR / service_folder
    pkg_dir = service_root / "app"
    pkg_name = f"ryva_test_{service_folder.replace('-', '_')}_app"
    if pkg_name not in sys.modules:
        pkg_spec = importlib.util.spec_from_file_location(
            pkg_name,
            pkg_dir / "__init__.py" if (pkg_dir / "__init__.py").exists() else None,
            submodule_search_locations=[str(pkg_dir)],
        )
        if pkg_spec is None:
            import types

            pkg_mod = types.ModuleType(pkg_name)
            pkg_mod.__path__ = [str(pkg_dir)]
            sys.modules[pkg_name] = pkg_mod
        else:
            pkg_mod = importlib.util.module_from_spec(pkg_spec)
            pkg_mod.__path__ = [str(pkg_dir)]
            sys.modules[pkg_name] = pkg_mod

    mod_name = f"{pkg_name}.main"
    spec = importlib.util.spec_from_file_location(mod_name, pkg_dir / "main.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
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
    notifications_app = _load_service_app("notification-worker")
    kitchen_app = _load_service_app("kitchen")

    for svc_app in (identity_app, catalog_app, orders_app, admin_app, notifications_app, kitchen_app):
        svc_app.dependency_overrides[get_db] = _override_get_db

    return {
        "identity": TestClient(identity_app),
        "catalog": TestClient(catalog_app),
        "orders": TestClient(orders_app),
        "admin": TestClient(admin_app),
        "notifications": TestClient(notifications_app),
        "kitchen": TestClient(kitchen_app),
    }


# ---------------------------------------------------------------------------
# Fixtures compartidas (Día 4 en adelante)
# ---------------------------------------------------------------------------
@pytest.fixture()
def seeded(db_session):
    """Catálogo demo sembrado; devuelve (producto 'RYVA Clasica', modificador 'Termino medio')."""
    from backend.scripts.seed_demo import seed_demo_data
    from tests.support.factories import seeded_clasica_and_termino

    seed_demo_data(db_session)
    return seeded_clasica_and_termino(db_session)


@pytest.fixture()
def new_session(test_engine):
    """
    Fábrica de sesiones nuevas, como las que abre cada request real.
    Evita leer un snapshot REPEATABLE READ anterior a los pedidos creados vía API.
    """
    return sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def notification_module(apps):
    """Importa un submódulo del notification-worker cargado como paquete aislado."""
    import importlib

    return lambda dotted: importlib.import_module(f"ryva_test_notification_worker_app.{dotted}")


@pytest.fixture()
def identity_module(apps):
    """Importa un submódulo del servicio identity cargado como paquete aislado."""
    import importlib

    return lambda dotted: importlib.import_module(f"ryva_test_identity_app.{dotted}")


@pytest.fixture()
def kitchen_module(apps):
    """Importa un submódulo del servicio kitchen cargado como paquete aislado."""
    import importlib

    return lambda dotted: importlib.import_module(f"ryva_test_kitchen_app.{dotted}")


@pytest.fixture()
def outbox(notification_module):
    return notification_module("workers.outbox_processor")


@pytest.fixture()
def outbox_poller(notification_module):
    return notification_module("workers.outbox_poller")


@pytest.fixture()
def kitchen_pubsub():
    """Suscripción al canal Redis de cocina, abierta antes de la acción bajo prueba."""
    from _common.messaging.kitchen_publisher import KITCHEN_CHANNEL, get_redis_client

    client = get_redis_client()
    pubsub = client.pubsub(ignore_subscribe_messages=True)
    pubsub.subscribe(KITCHEN_CHANNEL)
    try:
        yield pubsub
    finally:
        pubsub.close()
        client.close()
