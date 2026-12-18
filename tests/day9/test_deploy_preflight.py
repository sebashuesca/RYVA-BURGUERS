"""Día 9, Tarea 7: deploy.ps1 no arranca con -Execute si faltan valores reales o secretos."""

from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[2]
DEPLOY_PS1 = REPO_ROOT / "deploy" / "gcp" / "deploy.ps1"
DEPLOY_README = REPO_ROOT / "deploy" / "gcp" / "README.md"

PLACEHOLDER_PARAMS = ("SqlPrivateIp", "RedisHost", "TelegramAdminChatId", "Domain", "AdminEmail")


def ps1() -> str:
    return DEPLOY_PS1.read_text(encoding="utf-8")


def function_body(name: str) -> str:
    match = re.search(rf"function {name} \{{(.*?)\n\}}", ps1(), re.S)
    assert match, f"falta function {name}"
    return match.group(1)


def first_call(name: str) -> int:
    """Posición de la primera llamada a `name` fuera de su propia definición."""
    text = ps1()
    for match in re.finditer(rf"^\s*{name}\b", text, re.M):
        if not text[match.start():match.end() + 2].lstrip().startswith(f"{name} {{"):
            return match.start()
    raise AssertionError(f"{name} nunca se invoca")


def secret_names() -> list[str]:
    return re.findall(r"'[A-Z_]+=(ryva-[a-z0-9-]+):latest'", ps1())


def test_execute_refuses_placeholders():
    body = function_body("Assert-DeployInputs")
    assert "'^<.+>$'" in body
    assert "$Execute" in body and "WhatIfPreference" in body and "throw" in body
    for param in PLACEHOLDER_PARAMS:
        assert param in body, f"Assert-DeployInputs no revisa -{param}"
    # Antes de cualquier comando: preflight de secretos, build y despliegue.
    assert first_call("Assert-DeployInputs") < first_call("Test-SecretsExist")
    assert first_call("Assert-DeployInputs") < ps1().index("Push-Location")


def test_preflight_checks_every_secret():
    body = function_body("Test-SecretsExist")
    assert "$CommonSecrets" in body and "$TelegramSecrets" in body
    assert "'secrets', 'versions', 'describe', 'latest'" in body
    assert len(set(secret_names())) == 6
    text = ps1()
    assert first_call("Test-SecretsExist") < text.index("'== 1.")
    assert first_call("Test-SecretsExist") < text.index("'build', '-t'")


def test_non_ascii_powershell_scripts_have_utf8_bom():
    # Windows PowerShell 5.1 lee un .ps1 sin BOM como ANSI: «ejecutó» saldría como «ejecutÃ³».
    raw = DEPLOY_PS1.read_bytes()
    if any(byte > 0x7F for byte in raw):
        assert raw.startswith(b"\xef\xbb\xbf"), "deploy.ps1 tiene tildes: necesita BOM UTF-8"


def test_runbook_has_first_deploy_checklist():
    readme = DEPLOY_README.read_text(encoding="utf-8")
    assert "Primer despliegue" in readme
    for needle in ("roles/secretmanager.secretAccessor", "-WhatIf", "-RunBootstrapAdmin", "X-Forwarded-For"):
        assert needle in readme, f"el runbook no menciona {needle}"
