"""Día 11, Tarea 2: el stack de las pruebas E2E no comparte nada con el de desarrollo."""

from pathlib import Path
import re

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
BASE = REPO_ROOT / "docker-compose.yml"
OVERRIDE = REPO_ROOT / "docker-compose.e2e.yml"
STACK_PS1 = REPO_ROOT / "scripts" / "e2e_stack.ps1"


class ComposeLoader(yaml.SafeLoader):
    """Entiende las etiquetas de Compose: `!reset` → ("reset", None) y `!override` → ("override", valor)."""


ComposeLoader.add_constructor("!reset", lambda loader, node: ("reset", None))
ComposeLoader.add_constructor(
    "!override", lambda loader, node: ("override", loader.construct_sequence(node, deep=True))
)


def base_services() -> dict:
    return yaml.safe_load(BASE.read_text(encoding="utf-8"))["services"]


def override_services() -> dict:
    return yaml.load(OVERRIDE.read_text(encoding="utf-8"), Loader=ComposeLoader)["services"]


def test_e2e_never_reads_the_real_env():
    override = override_services()
    with_env = [name for name, service in base_services().items() if "env_file" in service]
    assert len(with_env) >= 8
    for name in with_env:
        # Sin `!override`, Compose sumaría los dos archivos y el .env real seguiría cargado.
        assert override[name]["env_file"] == ("override", [".env.e2e"]), name


def test_e2e_has_no_fixed_container_names():
    override = override_services()
    named = [name for name, service in base_services().items() if "container_name" in service]
    assert len(named) >= 10
    for name in named:
        assert override[name]["container_name"] == ("reset", None), name


def test_e2e_only_changes_isolation():
    for name, service in override_services().items():
        assert set(service) <= {"env_file", "container_name"}, f"{name} cambia algo más que el aislamiento"


def test_e2e_revalidation_stays_above_the_db_read_timeout():
    """Invariante del Día 10: el hilo de una revalidación colgada muere antes de que empiece la siguiente."""
    example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    read_timeout = float(re.search(r"^DB_READ_TIMEOUT_SECONDS=(\S+)", example, re.M).group(1))
    script = STACK_PS1.read_text(encoding="utf-8-sig")
    assert float(re.search(r"KDS_STREAM_REVALIDATE_SECONDS = '(\d+)'", script).group(1)) > read_timeout


def test_stack_script_only_touches_its_project():
    source = STACK_PS1.read_text(encoding="utf-8-sig")
    # Un único punto llama a docker, siempre con el proyecto fijo.
    assert len(re.findall(r"&\s*docker\b", source)) == 1
    assert re.search(r"'compose',\s*'-p',\s*'ryva-e2e',\s*'--env-file',\s*'\.env\.e2e'", source)
    assert "prune" not in source
    assert "NOTIFICATION_MODE" in source and "'simulator'" in source
