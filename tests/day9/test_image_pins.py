"""Día 9, Tarea 5: la verificación de migraciones usa un parche exacto de MySQL 8.0, el mismo que Cloud SQL."""

from pathlib import Path
import re

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE = REPO_ROOT / "docker-compose.yml"
DEPLOY_README = REPO_ROOT / "deploy" / "gcp" / "README.md"


def mysql_check_image() -> str:
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    return compose["services"]["mysql8"]["image"]


def test_mysql_check_image_is_pinned_to_a_patch():
    image = mysql_check_image()
    assert re.fullmatch(r"mysql:8\.0\.\d+", image), f"{image} no es un parche exacto de 8.0"


def test_deploy_readme_names_same_mysql_patch():
    patch = mysql_check_image().split(":", 1)[1]  # p. ej. 8.0.46
    minor = patch.rsplit(".", 1)[1]
    readme = DEPLOY_README.read_text(encoding="utf-8")
    assert f"MYSQL_8_0_{minor}" in readme, "el runbook debe crear Cloud SQL con el mismo parche que se verifica"
    assert patch in readme
