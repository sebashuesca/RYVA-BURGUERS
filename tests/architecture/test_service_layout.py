"""
Guardas de arquitectura (NO MONOLITO): se aplican al código real y, para probar que
muerden, a violaciones fabricadas en `tmp_path`.
"""

from pathlib import Path

import pytest

from tests.support.architecture_rules import (
    FILE_MAX_LINES,
    check_exception_handling,
    check_file_sizes,
    check_forbidden_modules,
    check_main_only_wires,
    check_routers_have_no_sql,
    check_services_are_http_free,
)

SERVICES_DIR = Path(__file__).resolve().parents[2] / "services"
LAYERED_SERVICES = ["identity", "catalog", "orders", "notification-worker", "admin-api", "kitchen"]


# --- Código real -------------------------------------------------------------------------


@pytest.mark.parametrize("service", LAYERED_SERVICES)
def test_service_is_layered(service):
    app_dir = SERVICES_DIR / service / "app"

    assert (app_dir / "routers").is_dir(), f"{service} no tiene routers/"
    assert check_main_only_wires(app_dir) == []
    assert check_routers_have_no_sql(app_dir) == []
    assert check_services_are_http_free(app_dir) == []


def test_no_python_module_exceeds_size_limit():
    assert check_file_sizes(SERVICES_DIR) == []


def test_exceptions_are_never_swallowed():
    assert check_exception_handling(SERVICES_DIR) == []


def test_dismantled_monoliths_do_not_come_back():
    assert check_forbidden_modules(SERVICES_DIR) == []


# --- Las guardas detectan violaciones fabricadas ------------------------------------------


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_main_guard_detects_routes_sql_and_size(tmp_path):
    _write(
        tmp_path / "main.py",
        "@app.get('/x')\ndef x(db):\n    return db.scalars(select(Order))\n" + "# relleno\n" * 40,
    )

    assert check_main_only_wires(tmp_path) == [
        "main.py define rutas",
        "main.py accede a la BD",
        "main.py supera 40 líneas",
    ]


def test_router_guard_detects_sql_and_core_imports(tmp_path):
    _write(tmp_path / "routers/ok.py", "from sqlalchemy.orm import Session\n")
    _write(tmp_path / "routers/sql.py", "def f(db):\n    db.execute('x')\n")
    _write(tmp_path / "routers/core.py", "from sqlalchemy import select\n")

    assert check_routers_have_no_sql(tmp_path) == [
        "routers/core.py importa sqlalchemy core (solo se permite Session)",
        "routers/sql.py mezcla SQL con HTTP",
    ]


def test_service_guard_detects_http_dependencies(tmp_path):
    _write(tmp_path / "services/pure.py", "def f():\n    return 1\n")
    _write(tmp_path / "services/web.py", "from fastapi import HTTPException\n")
    _write(tmp_path / "services/raises.py", "def f():\n    raise HTTPException(404)\n")

    assert check_services_are_http_free(tmp_path) == [
        "services/raises.py depende de FastAPI/HTTP",
        "services/web.py depende de FastAPI/HTTP",
    ]


def test_size_guard_detects_large_modules_and_skips_alembic(tmp_path):
    big = "x = 1\n" * (FILE_MAX_LINES + 1)
    _write(tmp_path / "svc/app/big.py", big)
    _write(tmp_path / "alembic/versions/huge.py", big)
    _write(tmp_path / "svc/app/small.py", "x = 1\n")

    assert check_file_sizes(tmp_path) == [f"svc/app/big.py tiene {FILE_MAX_LINES + 1} líneas (máx. {FILE_MAX_LINES})"]


def test_exception_guard_detects_swallowed_and_unlogged_errors(tmp_path):
    _write(
        tmp_path / "bad.py",
        "try:\n    f()\nexcept:\n    g()\n"  # 3: except desnudo
        "try:\n    f()\nexcept ValueError:\n    pass\n"  # 7: pass
        "try:\n    f()\nexcept Exception:\n    return None\n"  # 11: sin logger
        "try:\n    f()\nexcept Exception as exc: pass\n",  # 15: pass inline
    )
    _write(
        tmp_path / "good.py",
        "try:\n    f()\nexcept Exception:\n    logger.exception('x')\n"
        "try:\n    f()\nexcept Exception:\n    db.rollback()\n    raise\n"
        "try:\n    f()\nexcept KeyError:\n    return None\n"
        "try:\n    f()\nexcept Exception as exc:  # noqa: BLE001\n    detail = str(exc)\n    logger.error(detail)\n",
    )

    assert check_exception_handling(tmp_path) == [
        "bad.py:3 usa `except:` desnudo",
        "bad.py:7 silencia la excepción (`pass`)",
        "bad.py:11 captura Exception sin logger ni raise",
        "bad.py:15 silencia la excepción (`pass`)",
    ]


def test_forbidden_module_guard_detects_resurrected_order_service(tmp_path):
    assert check_forbidden_modules(tmp_path) == []
    _write(tmp_path / "_common/order_service.py", "from .use_cases.create_order import *  # wrapper\n")

    assert check_forbidden_modules(tmp_path) == ["_common/order_service.py no debe existir (monolito desarmado)"]
