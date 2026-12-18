"""Día 9, Tarea 6: las imágenes de servicio no llevan el runner de pruebas; `cryptography` se queda por PyMySQL."""

from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[2]
BASE = REPO_ROOT / "services" / "requirements.base.txt"
TESTS_REQS = REPO_ROOT / "tests" / "requirements.txt"
TESTS_DOCKERFILE = REPO_ROOT / "tests" / "Dockerfile"


def packages(path: Path) -> set[str]:
    names = set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line and not line.startswith("-"):
            names.add(re.split(r"[\[=<>~!]", line, maxsplit=1)[0].strip().lower())
    return names


def test_runtime_requirements_have_no_test_runner():
    assert "pytest" not in packages(BASE)


def test_cryptography_kept_for_pymysql_mysql8_auth():
    text = BASE.read_text(encoding="utf-8")
    assert "cryptography" in packages(BASE)
    assert "caching_sha2_password" in text, "explica por qué cryptography está en la base"


def test_tests_image_installs_test_requirements():
    reqs = TESTS_REQS.read_text(encoding="utf-8")
    assert "-r ../services/requirements.base.txt" in reqs
    assert "pytest" in packages(TESTS_REQS)
    dockerfile = TESTS_DOCKERFILE.read_text(encoding="utf-8")
    assert re.search(r"pip install .*-r /tmp/tests/requirements\.txt", dockerfile)
