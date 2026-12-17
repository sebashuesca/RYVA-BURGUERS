"""
Día 8 — kit de despliegue en GCP (Cloud Run tras un balanceador HTTPS). Pruebas estáticas:
el kit no se ejecuta aquí, pero sus decisiones de seguridad quedan fijadas.
"""

from pathlib import Path
import re

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
KIT = REPO_ROOT / "deploy" / "gcp"
DEPLOY_PS1 = KIT / "deploy.ps1"
URLMAP = KIT / "urlmap.yaml"
CLOUDRUN_ENV = KIT / "cloudrun.env"

API_SERVICES = {"identity", "catalog", "orders", "kitchen", "notification-worker", "admin-api"}
API_PREFIXES = {
    "/api/identity/": "identity",
    "/api/catalog/": "catalog",
    "/api/orders/": "orders",
    "/api/kitchen/": "kitchen",
    "/api/notifications/": "notification-worker",
    "/api/admin/": "admin-api",
}
SECRET_KEYS = (
    "JWT_SECRET_KEY",
    "MYSQL_PASSWORD",
    "REDIS_PASSWORD",
    "INTERNAL_SERVICE_TOKEN",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_WEBHOOK_SECRET",
)


def ps1() -> str:
    return DEPLOY_PS1.read_text(encoding="utf-8")


def services_table() -> list[str]:
    """Nombres de la tabla `$Services` de deploy.ps1 (cada uno se despliega con Deploy-Service)."""
    block = re.search(r"\$Services\s*=\s*@\((.*?)\n\)", ps1(), re.S)
    assert block, "deploy.ps1 debe declarar la tabla $Services"
    return re.findall(r"Name\s*=\s*'([a-z-]+)'", block.group(1))


def env_sections() -> dict[str, dict[str, str]]:
    sections: dict[str, dict[str, str]] = {}
    current = None
    for raw in CLOUDRUN_ENV.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = sections.setdefault(line[1:-1], {})
            continue
        assert current is not None, f"variable fuera de sección: {line}"
        key, _, value = line.partition("=")
        current[key.strip()] = value.strip()
    return sections


def test_every_service_deploy_uses_restricted_ingress():
    text = ps1()
    assert set(services_table()) == API_SERVICES | {"web"}
    # Un único `gcloud run deploy`, dentro de Deploy-Service, siempre con ingreso restringido.
    deploys = re.findall(r"'run',\s*'deploy'", text)
    assert len(deploys) == 1
    deploy_fn = re.search(r"function Deploy-Service \{(.*?)\n\}", text, re.S)
    assert deploy_fn, "falta function Deploy-Service"
    assert "'--ingress', 'internal-and-cloud-load-balancing'" in deploy_fn.group(1)
    assert re.findall(r"'--ingress',\s*'([^']+)'", text) == ["internal-and-cloud-load-balancing"]
    assert re.search(r"foreach \(\$svc in \$Services\)\s*\{\s*Deploy-Service \$svc", text)


def test_service_specific_flags():
    text = ps1()
    kitchen = re.search(r"@\{\s*Name\s*=\s*'kitchen'(.*?)\}", text, re.S).group(1)
    assert "'--timeout', '3600'" in kitchen and "'--no-cpu-throttling'" in kitchen
    worker = re.search(r"@\{\s*Name\s*=\s*'notification-worker'(.*?)\}", text, re.S).group(1)
    for flag in ("'--min-instances', '1'", "'--max-instances', '1'", "'--no-cpu-throttling'"):
        assert flag in worker
    identity = env_sections()["identity"]
    assert identity["CLIENT_IP_HEADER"] == "x-forwarded-for"
    assert identity["TRUSTED_PROXY_HOPS"] == "2"
    assert identity["TRUSTED_PROXY_CIDRS"] == "0.0.0.0/0,::/0"
    common = env_sections()["common"]
    assert common["REDIS_DB"] == "0"
    assert "DATABASE_URL" not in common


def test_no_secret_literal_in_deploy_files():
    for path in sorted(KIT.rglob("*")):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for key in SECRET_KEYS:
            for value in re.findall(rf"\b{key}\s*[=:]\s*([^\s,'\"]+)", text):
                assert re.fullmatch(r"ryva-[a-z0-9-]+:latest", value), f"{path.name}: {key}={value}"
    for section, values in env_sections().items():
        leaked = set(values) & set(SECRET_KEYS)
        assert not leaked, f"cloudrun.env [{section}] no puede llevar secretos: {leaked}"
    # Cada secreto se inyecta desde Secret Manager en algún servicio.
    text = ps1()
    for key in SECRET_KEYS:
        assert f"{key}=ryva-" in text, f"{key} no se monta con --set-secrets"


def test_migrate_job_uses_admin_api_image():
    text = ps1()
    for job in ("ryva-migrate", "ryva-bootstrap-admin"):
        stmt = re.search(rf"'jobs',\s*'deploy',\s*'{job}'([^\n]*)", text)
        assert stmt, f"falta el job {job}"
        assert "(Get-Image 'admin-api')" in stmt.group(1)
    migrate = re.search(r"'jobs',\s*'deploy',\s*'ryva-migrate'([^\n]*)", text).group(1)
    assert "'--command', 'alembic'" in migrate and "'--args', 'upgrade,head'" in migrate
    # Las migraciones corren (y terminan) antes de desplegar cualquier servicio.
    deploy_loop = re.search(r"foreach \(\$svc in \$Services\)\s*\{\s*Deploy-Service", text).start()
    assert text.index("'execute', 'ryva-migrate', '--wait'") < deploy_loop


def test_urlmap_routes_every_api_prefix_with_rewrite():
    urlmap = yaml.safe_load(URLMAP.read_text(encoding="utf-8"))
    assert urlmap["defaultService"].endswith("/backendServices/ryva-web-backend")
    (matcher,) = urlmap["pathMatchers"]
    assert matcher["defaultService"].endswith("/backendServices/ryva-web-backend")
    routed = {}
    for rule in matcher["routeRules"]:
        (match,) = rule["matchRules"]
        routed[match["prefixMatch"]] = rule
    assert set(routed) == set(API_PREFIXES)
    for prefix, service in API_PREFIXES.items():
        rule = routed[prefix]
        assert rule["service"].endswith(f"/backendServices/ryva-{service}-backend")
        assert rule["routeAction"]["urlRewrite"]["pathPrefixRewrite"] == "/"


def test_whatif_is_the_default():
    text = ps1()
    assert re.search(r"\[switch\]\$Execute", text)
    # Sin -Execute (o con -WhatIf) los comandos solo se imprimen.
    step = re.search(r"function Invoke-Step \{(.*?)\n\}", text, re.S).group(1)
    assert "$Execute" in step and "WhatIfPreference" in step and "Write-Host" in step
