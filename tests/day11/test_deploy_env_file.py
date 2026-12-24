"""Día 11, Tarea 1: las variables de Cloud Run viajan en un YAML temporal, no en la línea de comandos.

`scripts/check_deploy_preflight.ps1` ejecuta deploy.ps1 y compara el YAML byte a byte con los archivos de
`tests/support/deploy_env/`; aquí se comprueba, con un parser YAML de verdad, que esos archivos dicen lo
mismo que `cloudrun.env`.
"""

from pathlib import Path
import re

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
KIT = REPO_ROOT / "deploy" / "gcp"
REFERENCES = REPO_ROOT / "tests" / "support" / "deploy_env"

# Los mismos parámetros que usa check_deploy_preflight.ps1.
PARAMS = {
    "{{SQL_PRIVATE_IP}}": "10.0.0.2",
    "{{REDIS_HOST}}": "10.0.0.3",
    "{{TELEGRAM_ADMIN_CHAT_ID}}": "-100: 'x' #1 ^&@ ñ",
}


def ps1() -> str:
    return (KIT / "deploy.ps1").read_text(encoding="utf-8-sig")


def function_body(name: str) -> str:
    match = re.search(rf"function {name}\b[^\n]*\{{(.*?)\n\}}", ps1(), re.S)
    assert match, f"falta function {name}"
    return match.group(1)


def expected_env(service: str) -> dict[str, str]:
    env: dict[str, str] = {}
    section = None
    for raw in (KIT / "cloudrun.env").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            section = line.strip("[]")
        elif section in ("common", service):
            key, value = line.split("=", 1)
            for placeholder, real in PARAMS.items():
                value = value.replace(placeholder, real)
            env[key] = value
    return env


@pytest.mark.parametrize("service", ["identity", "notification-worker"])
def test_reference_yaml_matches_cloudrun_env(service):
    parsed = yaml.safe_load((REFERENCES / f"{service}.yaml").read_text(encoding="utf-8"))
    assert parsed == expected_env(service)
    # gcloud exige texto: "3306" y "true" no pueden llegar como número o booleano.
    assert all(type(value) is str for value in parsed.values())


def test_deploy_never_uses_inline_env_vars():
    assert "--set-env-vars" not in ps1()
    assert "^@^" not in ps1()


def test_env_file_is_always_removed():
    body = function_body("Invoke-GcloudWithEnv")
    assert "finally" in body
    assert "Remove-Item" in body.split("finally", 1)[1]


def test_env_vars_reject_secret_keys():
    body = function_body("Get-EnvVars")
    assert "$CommonSecrets" in body and "$TelegramSecrets" in body and "throw" in body
