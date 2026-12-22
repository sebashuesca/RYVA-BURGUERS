"""Día 10, Tarea 6: el preflight rechaza parámetros vacíos y secretos no habilitados.

El comportamiento se prueba en Windows con `scripts/check_deploy_preflight.ps1` (gcloud y docker falsos);
aquí solo se fija lo que no debe perderse aunque nadie corra ese script.
"""

from pathlib import Path
import re

REPO_ROOT = Path(__file__).resolve().parents[2]
DEPLOY_PS1 = REPO_ROOT / "deploy" / "gcp" / "deploy.ps1"
CHECK_PS1 = REPO_ROOT / "scripts" / "check_deploy_preflight.ps1"


def function_body(name: str) -> str:
    match = re.search(rf"function {name} \{{(.*?)\n\}}", DEPLOY_PS1.read_text(encoding="utf-8-sig"), re.S)
    assert match, f"falta function {name}"
    return match.group(1)


def test_every_text_parameter_is_checked():
    source = DEPLOY_PS1.read_text(encoding="utf-8-sig")
    params = set(re.findall(r"\[string\]\$(\w+)", source.split("\nparam(", 1)[1].split("\n)", 1)[0]))
    body = function_body("Assert-DeployInputs")
    checked = set(re.findall(r"^\s+(\w+)\s+= \$\1\b", body, re.M)) | set(re.findall(r"\$inputs\['(\w+)'\]", body))
    assert len(params) == 13
    assert checked == params
    assert "IsNullOrWhiteSpace" in body


def test_preflight_requires_enabled_secrets():
    body = function_body("Test-SecretsExist")
    assert "'value(state)'" in body
    assert "'ENABLED'" in body
    assert "throw" in body


def test_check_script_never_reaches_the_real_tools():
    source = CHECK_PS1.read_text(encoding="utf-8-sig")
    # Aborta si gcloud o docker no resuelven a los dobles, y limpia siempre.
    assert "Get-Command" in source and "throw" in source and "finally" in source
    # `-Execute` solo aparece después de esa comprobación.
    assert source.index("Get-Command") < source.index("-Execute'")


def test_powershell_scripts_with_accents_have_bom():
    for script in (DEPLOY_PS1, CHECK_PS1):
        raw = script.read_bytes()
        if any(byte > 0x7F for byte in raw):
            assert raw.startswith(b"\xef\xbb\xbf"), f"{script.name} tiene tildes: necesita BOM UTF-8"
