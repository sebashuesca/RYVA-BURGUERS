"""
Guardas de arquitectura (NO MONOLITO): se aplican al código real y, para probar que
muerden, a violaciones fabricadas en `tmp_path`.
"""

from pathlib import Path

import pytest

from tests.support.architecture_rules import (
    FILE_MAX_LINES,
    check_app_repositories_are_http_free,
    check_common_http_allowlist,
    check_dockerfiles_honor_port,
    check_exception_handling,
    check_file_sizes,
    check_forbidden_modules,
    check_layer_purity,
    check_main_only_wires,
    check_routers_have_no_private_http_raises,
    check_routers_have_no_sql,
    check_routers_skip_repositories,
    check_services_are_http_free,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICES_DIR = REPO_ROOT / "services"
COMMON_DIR = SERVICES_DIR / "_common"
SCRIPTS_DIR = REPO_ROOT / "backend" / "scripts"
TESTS_DIR = REPO_ROOT / "tests"
LAYERED_SERVICES = ["identity", "catalog", "orders", "notification-worker", "admin-api", "kitchen"]


# --- Código real -------------------------------------------------------------------------


def test_every_service_is_guarded():
    found = sorted(p.parent.parent.name for p in SERVICES_DIR.glob("*/app/main.py"))
    assert found == sorted(LAYERED_SERVICES), "un servicio nuevo debe entrar en LAYERED_SERVICES"


@pytest.mark.parametrize("service", LAYERED_SERVICES)
def test_service_is_layered(service):
    app_dir = SERVICES_DIR / service / "app"

    assert (app_dir / "routers").is_dir(), f"{service} no tiene routers/"
    assert check_main_only_wires(app_dir) == []
    assert check_routers_have_no_sql(app_dir) == []
    assert check_routers_skip_repositories(app_dir) == []
    assert check_routers_have_no_private_http_raises(app_dir) == []
    assert check_services_are_http_free(app_dir) == []
    assert check_app_repositories_are_http_free(app_dir) == []


def test_common_layers_are_pure():
    assert check_layer_purity(COMMON_DIR) == []


def test_only_declared_http_adapters_in_common_import_fastapi():
    assert check_common_http_allowlist(COMMON_DIR) == []


@pytest.mark.parametrize(
    "root", [SERVICES_DIR, SCRIPTS_DIR, TESTS_DIR], ids=["services", "backend-scripts", "tests"]
)
def test_no_python_module_exceeds_size_limit(root):
    assert check_file_sizes(root) == []


@pytest.mark.parametrize("root", [SERVICES_DIR, SCRIPTS_DIR], ids=["services", "backend-scripts"])
def test_exceptions_are_never_swallowed(root):
    assert check_exception_handling(root) == []


def test_every_service_dockerfile_honors_port():
    found = sorted(p.parent.name for p in SERVICES_DIR.glob("*/Dockerfile"))
    assert found == sorted(LAYERED_SERVICES), "cada servicio debe tener su Dockerfile"
    assert check_dockerfiles_honor_port(SERVICES_DIR) == []


def test_port_guard_detects_hardcoded_cmd(tmp_path):
    _write(tmp_path / "bad/Dockerfile", 'CMD ["uvicorn", "app.main:app", "--port", "8000"]\n')
    _write(tmp_path / "good/Dockerfile", 'CMD ["sh", "-c", "exec uvicorn app.main:app --port ${PORT:-8000}"]\n')

    assert check_dockerfiles_honor_port(tmp_path) == [
        "bad/Dockerfile: el CMD no usa ${PORT:-8000}",
        "bad/Dockerfile: el CMD fija --port 8000",
    ]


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


def test_layer_purity_guard_detects_web_and_sql_leaks(tmp_path):
    _write(tmp_path / "domain/ok.py", "from dataclasses import dataclass\n")
    _write(tmp_path / "domain/sql.py", "from sqlalchemy.orm import Session\n")
    _write(tmp_path / "domain/web.py", "from fastapi import HTTPException\n")
    _write(tmp_path / "use_cases/ok.py", "from sqlalchemy.orm import Session\n")
    _write(tmp_path / "use_cases/web.py", "raise HTTPException(404)\n")
    _write(tmp_path / "repositories/web.py", "from starlette.requests import Request\n")

    assert check_layer_purity(tmp_path) == [
        "_common/domain/sql.py depende de SQLAlchemy (el dominio es puro)",
        "_common/domain/web.py depende de FastAPI/HTTP",
        "_common/use_cases/web.py depende de FastAPI/HTTP",
        "_common/repositories/web.py depende de FastAPI/HTTP",
    ]


def test_common_http_allowlist_guard_detects_new_adapters(tmp_path):
    for allowed in ("auth.py", "http_errors.py", "health.py"):
        _write(tmp_path / allowed, "from fastapi import Depends\n")
    _write(tmp_path / "order_helpers.py", "from fastapi import HTTPException\n")
    _write(tmp_path / "security/tokens.py", "from fastapi import Header\n")
    _write(tmp_path / "schemas.py", "from pydantic import BaseModel\n")

    assert check_common_http_allowlist(tmp_path) == [
        "_common/order_helpers.py importa FastAPI/HTTP y no es un adaptador permitido",
        "_common/security/tokens.py importa FastAPI/HTTP y no es un adaptador permitido",
    ]


def test_router_guard_detects_direct_repository_imports(tmp_path):
    _write(tmp_path / "routers/ok.py", "from ..services import menu_service\n")
    _write(tmp_path / "routers/local.py", "from ..repositories import menu_repository as repo\n")
    _write(tmp_path / "routers/shared.py", "from _common.repositories.order_repository import load_order_full\n")

    assert check_routers_skip_repositories(tmp_path) == [
        "routers/local.py importa repositorios directamente",
        "routers/shared.py importa repositorios directamente",
    ]


def test_router_guard_detects_private_helpers_raising_http(tmp_path):
    _write(
        tmp_path / "routers/ok.py",
        "def _role_of(user):\n    return user.role\n\n"
        "@router.get('/x')\ndef x():\n    raise HTTPException(404, 'no')\n",
    )
    _write(
        tmp_path / "routers/rule.py",
        "def _ensure_staff(user):\n    if not user:\n        raise HTTPException(status.HTTP_401_UNAUTHORIZED, 'x')\n",
    )
    _write(tmp_path / "routers/qualified.py", "def _check():\n    raise fastapi.HTTPException(403)\n")
    _write(
        tmp_path / "routers/asyncrule.py",
        "async def _ensure_owner(user):\n    if not user:\n        raise HTTPException(403, 'x')\n",
    )

    assert check_routers_have_no_private_http_raises(tmp_path) == [
        "routers/asyncrule.py:_ensure_owner lanza HTTPException (regla de negocio en el router)",
        "routers/qualified.py:_check lanza HTTPException (regla de negocio en el router)",
        "routers/rule.py:_ensure_staff lanza HTTPException (regla de negocio en el router)",
    ]


def test_app_repository_guard_detects_http_dependencies(tmp_path):
    _write(tmp_path / "repositories/ok.py", "from sqlalchemy import select\n")
    _write(tmp_path / "repositories/web.py", "from fastapi import HTTPException\n")

    assert check_app_repositories_are_http_free(tmp_path) == ["repositories/web.py depende de FastAPI/HTTP"]
