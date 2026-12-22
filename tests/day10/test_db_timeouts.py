"""Día 10, Tarea 5: el engine compartido limita conexión y lectura; migraciones y scripts no se cortan."""

import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

import pytest
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.exc import OperationalError

from _common import db as db_module

REPO_ROOT = Path(__file__).resolve().parents[2]
MYSQL_URL = "mysql+pymysql://u:p@h/db"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("DB_CONNECT_TIMEOUT_SECONDS", "DB_READ_TIMEOUT_SECONDS"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture()
def hung_server():
    """Acepta conexiones TCP y nunca contesta: así se ve una BD colgada."""
    server = socket.create_server(("127.0.0.1", 0))
    held = []
    stop = threading.Event()
    server.settimeout(0.1)

    def accept():
        while not stop.is_set():
            try:
                held.append(server.accept()[0])
            except TimeoutError:
                continue

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    yield server.getsockname()[1]
    stop.set()
    thread.join(2)
    for conn in held:
        conn.close()
    server.close()


def test_hung_server_fails_within_timeout(hung_server, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"mysql+pymysql://u:p@127.0.0.1:{hung_server}/db")
    monkeypatch.setenv("DB_CONNECT_TIMEOUT_SECONDS", "0.3")
    monkeypatch.setenv("DB_READ_TIMEOUT_SECONDS", "0.3")
    outcome = []

    def connect():
        try:
            db_module.create_db_engine().connect()
        except OperationalError as exc:
            outcome.append(exc)

    # Hilo daemon: si el límite no funcionara, la prueba falla en vez de colgar la suite.
    worker = threading.Thread(target=connect, daemon=True)
    started = time.monotonic()
    worker.start()
    worker.join(3)

    assert not worker.is_alive(), "la conexión a una BD colgada no tiene límite"
    assert outcome and time.monotonic() - started < 3


def test_slow_query_is_cut_and_the_engine_recovers(test_engine, monkeypatch):
    monkeypatch.setenv("DB_READ_TIMEOUT_SECONDS", "0.5")
    engine = db_module.create_db_engine()
    try:
        started = time.monotonic()
        with pytest.raises(OperationalError), engine.connect() as conn:
            conn.execute(text("SELECT SLEEP(3)"))
        assert time.monotonic() - started < 2
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT 1")) == 1
    finally:
        engine.dispose()


def test_default_timeouts():
    assert db_module.db_connect_args(MYSQL_URL) == {"connect_timeout": 5.0, "read_timeout": 10.0, "write_timeout": 10.0}
    # `get_database_url` devuelve un objeto URL cuando no hay DATABASE_URL.
    assert db_module.db_connect_args(URL.create("mysql+pymysql", host="h"))["read_timeout"] == 10.0


@pytest.mark.parametrize("raw, expected", [("2.5", 2.5), ("", 10.0), ("abc", 10.0), ("0", 10.0), ("-1", 10.0), ("inf", 10.0)])
def test_read_timeout_from_env(monkeypatch, raw, expected):
    monkeypatch.setenv("DB_READ_TIMEOUT_SECONDS", raw)
    assert db_module.db_connect_args(MYSQL_URL)["read_timeout"] == expected


def test_sqlite_url_gets_no_mysql_args():
    assert db_module.db_connect_args("sqlite:///:memory:") == {"check_same_thread": False}


def test_revalidation_gives_up_before_the_database_does(kitchen_module):
    """El stream deja de esperar a los 5 s; cada lectura del hilo colgado muere a los 10 s, antes de la revalidación siguiente."""
    stream = kitchen_module("routers.stream")
    read_timeout = db_module.db_connect_args(MYSQL_URL)["read_timeout"]
    assert stream.stream_revalidate_timeout_seconds() < read_timeout < stream.stream_revalidate_seconds()


def test_services_use_the_bounded_engine():
    """APIs (`get_db`) y revalidación del KDS (`SessionLocal`) comparten el mismo engine limitado."""
    from _common.db import SessionLocal

    assert SessionLocal.kw["bind"] is db_module.engine
    _args, params = db_module.engine.dialect.create_connect_args(db_module.engine.url)
    assert "read_timeout" not in params  # no viene de la URL: lo pone connect_args
    with SessionLocal() as session:
        assert session.connection().connection.driver_connection._read_timeout == 10.0


def test_scripts_run_without_read_timeout():
    """`python -m backend.scripts...` (admin-api) puede tener sentencias largas: sin límite de lectura."""
    with db_module.script_session_factory()() as session:
        driver = session.connection().connection.driver_connection
        assert driver._read_timeout is None and driver._write_timeout is None
        assert driver.connect_timeout == 5.0  # una BD inalcanzable sí falla pronto


@pytest.mark.parametrize("script", ["bootstrap_admin", "seed_demo"])
def test_admin_scripts_use_the_script_session(script):
    source = (REPO_ROOT / "backend" / "scripts" / f"{script}.py").read_text(encoding="utf-8")
    assert "script_session_factory" in source
    assert "SessionLocal" not in source


def test_migrations_are_not_cut_by_the_read_timeout():
    """Con lectura a 0.5 s, el engine REAL de alembic/env.py aguanta una sentencia de 1.5 s."""
    probe = """
import sys
from sqlalchemy import text
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext

original = MigrationContext.run_migrations
def slow(self, **kw):
    assert self.connection.scalar(text("SELECT SLEEP(1.5)")) == 0
    print("SENTENCIA LARGA OK")
MigrationContext.run_migrations = slow
command.upgrade(Config("alembic.ini"), "head")
"""
    env = {**os.environ, "DB_READ_TIMEOUT_SECONDS": "0.5", "PYTHONPATH": str(REPO_ROOT / "services")}
    result = subprocess.run(
        [sys.executable, "-c", probe], cwd=REPO_ROOT / "services", env=env, capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "SENTENCIA LARGA OK" in result.stdout
