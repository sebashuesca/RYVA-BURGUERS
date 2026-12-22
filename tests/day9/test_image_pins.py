"""La verificación de migraciones usa un parche exacto de MySQL 8.4 LTS, el que documenta el runbook (Días 9 y 10)."""

from pathlib import Path
import re

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE = REPO_ROOT / "docker-compose.yml"
DEPLOY_README = REPO_ROOT / "deploy" / "gcp" / "README.md"
CHECK_SCRIPT = REPO_ROOT / "scripts" / "check_mysql8_migrations.ps1"


def mysql_check_image() -> str:
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    return compose["services"]["mysql8"]["image"]


def test_mysql_check_image_is_pinned_to_an_lts_patch():
    image = mysql_check_image()
    assert re.fullmatch(r"mysql:8\.4\.\d+", image), f"{image} no es un parche exacto de 8.4"


def test_deploy_readme_targets_the_same_mysql():
    patch = mysql_check_image().split(":", 1)[1]  # p. ej. 8.4.13
    readme = DEPLOY_README.read_text(encoding="utf-8")
    assert "--database-version=MYSQL_8_4 " in readme
    # Sin esto, 8.4 se crea en Enterprise Plus (más cara).
    assert "--edition=enterprise" in readme
    assert patch in readme and "databaseInstalledVersion" in readme
    assert "MYSQL_8_0" not in readme


def test_migration_check_proves_auth_without_native_password():
    source = CHECK_SCRIPT.read_text(encoding="utf-8")
    assert "caching_sha2_password" in source and "mysql_native_password" in source
    # La primera conexión es la que exige el intercambio RSA (cryptography): antes que Alembic.
    assert source.index('Invoke-AuthCheck "') < source.index('Invoke-Alembic "')
    cycle = ['@("upgrade", "head")', '@("downgrade", "base")', '@("check")']
    positions = [source.index(step) for step in cycle]
    assert positions == sorted(positions) and source.count('@("upgrade", "head")') == 2
