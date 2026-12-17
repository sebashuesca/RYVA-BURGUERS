import importlib

import pytest
from sqlalchemy.orm import sessionmaker

from _common.messaging.kitchen_publisher import KITCHEN_CHANNEL, get_redis_client
from backend.scripts.seed_demo import seed_demo_data
from tests.support.factories import seeded_clasica_and_termino


@pytest.fixture()
def seeded(db_session):
    """Catálogo demo sembrado; devuelve (producto 'RYVA Clasica', modificador 'Termino medio')."""
    seed_demo_data(db_session)
    return seeded_clasica_and_termino(db_session)


@pytest.fixture()
def new_session(test_engine):
    """
    Fábrica de sesiones nuevas, como las que abre cada request real.
    Evita leer un snapshot REPEATABLE READ anterior a los pedidos creados vía API.
    """
    factory = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    return factory


@pytest.fixture()
def outbox(apps):
    """Módulo workers.outbox_processor del notification-worker (cargado como paquete aislado)."""
    return importlib.import_module("ryva_test_notification_worker_app.workers.outbox_processor")


@pytest.fixture()
def outbox_poller(apps):
    return importlib.import_module("ryva_test_notification_worker_app.workers.outbox_poller")


@pytest.fixture()
def kitchen_pubsub():
    """Suscripción al canal Redis de cocina, abierta antes de la acción bajo prueba."""
    client = get_redis_client()
    pubsub = client.pubsub(ignore_subscribe_messages=True)
    pubsub.subscribe(KITCHEN_CHANNEL)
    try:
        yield pubsub
    finally:
        pubsub.close()
        client.close()
