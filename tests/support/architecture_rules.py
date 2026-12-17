"""Reglas de arquitectura como funciones puras: devuelven la lista de violaciones encontradas."""

import ast
from pathlib import Path
import re

MAIN_MAX_LINES = 40
FILE_MAX_LINES = 300

ROUTE_DECORATOR = re.compile(r"@(app|router)\.(get|post|put|patch|delete)\(")
SQL_HINT = re.compile(r"\bselect\(|\bdb\.(add|commit|scalar|scalars|execute|query|delete|flush)\(")
SQLALCHEMY_CORE_IMPORT = re.compile(r"^\s*(from sqlalchemy import|import sqlalchemy\b)", re.MULTILINE)
WEB_FRAMEWORK = re.compile(r"^\s*(from|import) (fastapi|starlette)\b|\bHTTPException\b", re.MULTILINE)
EXCEPT_CLAUSE = re.compile(r"^(?P<indent>\s*)except\b(?P<what>[^:]*):(?P<inline>.*)$")
HANDLED = re.compile(r"\blogger\.\w+\(|\braise\b")


# Monolitos desarmados que no pueden volver, ni como wrapper de compatibilidad.
FORBIDDEN_MODULES = ("_common/order_service.py",)


PORT_EXPANSION = "${PORT:-8000}"
HARDCODED_PORT = re.compile(r"--port[\s\"',]+8000\b")


def check_dockerfiles_honor_port(services_root: Path) -> list[str]:
    """Cloud Run inyecta $PORT: el CMD de cada imagen debe leerlo (con 8000 por defecto)."""
    violations: list[str] = []
    for dockerfile in sorted(services_root.glob("*/Dockerfile")):
        name = dockerfile.parent.name
        cmd_lines = [ln for ln in dockerfile.read_text(encoding="utf-8").splitlines() if ln.startswith("CMD")]
        cmd = " ".join(cmd_lines)
        if PORT_EXPANSION not in cmd:
            violations.append(f"{name}/Dockerfile: el CMD no usa {PORT_EXPANSION}")
        if HARDCODED_PORT.search(cmd):
            violations.append(f"{name}/Dockerfile: el CMD fija --port 8000")
    return violations


def check_forbidden_modules(services_root: Path) -> list[str]:
    return [f"{rel} no debe existir (monolito desarmado)" for rel in FORBIDDEN_MODULES if (services_root / rel).exists()]


SQLALCHEMY_ANY_IMPORT = re.compile(r"^\s*(from|import) sqlalchemy\b", re.MULTILINE)
REPOSITORY_IMPORT = re.compile(r"^\s*(from|import) \S*\brepositories\b", re.MULTILINE)

# Únicos módulos de `_common` que son adaptadores HTTP (pueden importar FastAPI/Starlette).
COMMON_HTTP_ADAPTERS = frozenset({"auth.py", "http_errors.py", "health.py"})


def check_layer_purity(common_dir: Path) -> list[str]:
    """`_common/domain` sin SQLAlchemy ni web; `_common/use_cases` y `_common/repositories` sin web."""
    problems = []
    for layer, forbid_sql in (("domain", True), ("use_cases", False), ("repositories", False)):
        for module in sorted((common_dir / layer).rglob("*.py")):
            src = module.read_text(encoding="utf-8")
            name = f"{layer}/{module.relative_to(common_dir / layer).as_posix()}"
            if WEB_FRAMEWORK.search(src):
                problems.append(f"_common/{name} depende de FastAPI/HTTP")
            if forbid_sql and SQLALCHEMY_ANY_IMPORT.search(src):
                problems.append(f"_common/{name} depende de SQLAlchemy (el dominio es puro)")
    return problems


def check_common_http_allowlist(common_dir: Path) -> list[str]:
    return [
        f"_common/{_rel(module, common_dir)} importa FastAPI/HTTP y no es un adaptador permitido"
        for module in _python_files(common_dir)
        if _rel(module, common_dir) not in COMMON_HTTP_ADAPTERS and WEB_FRAMEWORK.search(module.read_text(encoding="utf-8"))
    ]


def check_app_repositories_are_http_free(app_dir: Path) -> list[str]:
    return [
        f"repositories/{module.name} depende de FastAPI/HTTP"
        for module in sorted((app_dir / "repositories").glob("*.py"))
        if WEB_FRAMEWORK.search(module.read_text(encoding="utf-8"))
    ]


def check_routers_skip_repositories(app_dir: Path) -> list[str]:
    """HTTP -> servicios/casos de uso -> repositorios: un router nunca salta a la capa de datos."""
    return [
        f"routers/{router.name} importa repositorios directamente"
        for router in sorted((app_dir / "routers").glob("*.py"))
        if REPOSITORY_IMPORT.search(router.read_text(encoding="utf-8"))
    ]


def _raises_http_exception(node: ast.AST) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.Raise) and child.exc is not None:
            target = child.exc.func if isinstance(child.exc, ast.Call) else child.exc
            name = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", None)
            if name == "HTTPException":
                return True
    return False


def check_routers_have_no_private_http_raises(app_dir: Path) -> list[str]:
    """Las reglas de negocio no viven en helpers privados del router: van a dominio/servicios como DomainError."""
    problems = []
    for router in sorted((app_dir / "routers").glob("*.py")):
        tree = ast.parse(router.read_text(encoding="utf-8"))
        for node in tree.body:
            is_function = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            if is_function and node.name.startswith("_") and _raises_http_exception(node):
                problems.append(f"routers/{router.name}:{node.name} lanza HTTPException (regla de negocio en el router)")
    return problems


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def _python_files(root: Path) -> list[Path]:
    return sorted(
        p for p in root.rglob("*.py") if "__pycache__" not in p.parts and "alembic" not in p.relative_to(root).parts
    )


def check_main_only_wires(app_dir: Path) -> list[str]:
    main = app_dir / "main.py"
    if not main.exists():
        return [f"{main.name} no existe"]
    src = main.read_text(encoding="utf-8")
    problems = []
    if ROUTE_DECORATOR.search(src):
        problems.append("main.py define rutas")
    if SQL_HINT.search(src):
        problems.append("main.py accede a la BD")
    if len(src.splitlines()) > MAIN_MAX_LINES:
        problems.append(f"main.py supera {MAIN_MAX_LINES} líneas")
    return problems


def check_routers_have_no_sql(app_dir: Path) -> list[str]:
    problems = []
    for router in sorted((app_dir / "routers").glob("*.py")):
        src = router.read_text(encoding="utf-8")
        if SQL_HINT.search(src):
            problems.append(f"routers/{router.name} mezcla SQL con HTTP")
        if SQLALCHEMY_CORE_IMPORT.search(src):
            problems.append(f"routers/{router.name} importa sqlalchemy core (solo se permite Session)")
    return problems


def check_services_are_http_free(app_dir: Path) -> list[str]:
    problems = []
    for module in sorted((app_dir / "services").glob("*.py")):
        if WEB_FRAMEWORK.search(module.read_text(encoding="utf-8")):
            problems.append(f"services/{module.name} depende de FastAPI/HTTP")
    return problems


def check_file_sizes(root: Path, limit: int = FILE_MAX_LINES) -> list[str]:
    return [
        f"{_rel(p, root)} tiene {n} líneas (máx. {limit})"
        for p in _python_files(root)
        if (n := len(p.read_text(encoding="utf-8").splitlines())) > limit
    ]


def _handler_body(lines: list[str], start: int, indent: int) -> list[str]:
    body = []
    for line in lines[start + 1 :]:
        if line.strip() == "":
            continue
        if len(line) - len(line.lstrip()) <= indent:
            break
        body.append(line.strip())
    return body


def check_exception_handling(root: Path) -> list[str]:
    """
    - Prohibido `except:` desnudo y cualquier handler cuyo cuerpo sea solo `pass`/`...`.
    - `except Exception`/`BaseException` debe loguear (logger.*) o relanzar (raise)
      dentro de sus 3 primeras líneas.
    """
    problems = []
    for path in _python_files(root):
        lines = path.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            match = EXCEPT_CLAUSE.match(line)
            if not match:
                continue
            where = f"{_rel(path, root)}:{i + 1}"
            what, inline = match["what"].strip(), match["inline"].split("#", 1)[0].strip()
            body = [inline] if inline else _handler_body(lines, i, len(match["indent"]))
            if what == "":
                problems.append(f"{where} usa `except:` desnudo")
            if body and all(stmt in ("pass", "...") for stmt in body):
                problems.append(f"{where} silencia la excepción (`pass`)")
            elif re.search(r"\b(Base)?Exception\b", what) and not any(HANDLED.search(s) for s in body[:3]):
                problems.append(f"{where} captura {what} sin logger ni raise")
    return problems
