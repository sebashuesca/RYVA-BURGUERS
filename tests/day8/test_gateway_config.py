"""
Día 8 — el gateway sirve el SPA en el mismo origen que la API y no bufferiza el stream SSE.

Pruebas estáticas sobre los archivos de configuración (nginx no corre dentro de pytest).
"""

from pathlib import Path
import re

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
GATEWAY_CONF = REPO_ROOT / "gateway" / "nginx.conf"
SPA_CONF = REPO_ROOT / "frontend" / "nginx.spa.conf"
SPA_HEADERS = REPO_ROOT / "frontend" / "nginx.security-headers.conf"
SNIPPET_INCLUDE = "include /etc/nginx/snippets/security-headers.conf"
SECURITY_HEADERS = ("Content-Security-Policy", "X-Frame-Options", "X-Content-Type-Options", "Referrer-Policy")
FRONTEND_DOCKERFILE = REPO_ROOT / "frontend" / "Dockerfile"
COMPOSE = REPO_ROOT / "docker-compose.yml"

CSP = "default-src 'self'; connect-src 'self'; frame-ancestors 'none'"


def _strip_comments(text: str) -> str:
    return "\n".join(line.split("#", 1)[0] for line in text.splitlines())


def location_blocks(conf: str) -> dict[str, str]:
    """`{"<modificador> <ruta>": cuerpo}` de cada `location`, con llaves balanceadas."""
    text = _strip_comments(conf)
    blocks: dict[str, str] = {}
    for match in re.finditer(r"location\s+([^{]+?)\s*\{", text):
        depth, start = 1, match.end()
        i = start
        while depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        blocks[" ".join(match.group(1).split())] = text[start : i - 1]
    return blocks


def server_level(conf: str) -> str:
    """Directivas del `server` fuera de cualquier `location`."""
    text = _strip_comments(conf)
    for body in location_blocks(conf).values():
        text = text.replace(body, "")
    return text


def directives(body: str) -> list[str]:
    return [" ".join(d.split()) for d in body.split(";") if d.strip()]


def test_stream_location_disables_buffering():
    blocks = location_blocks(GATEWAY_CONF.read_text(encoding="utf-8"))
    stream = blocks.get("= /api/kitchen/stream") or blocks.get("/api/kitchen/stream")
    assert stream is not None, "falta location para /api/kitchen/stream"
    found = directives(stream)
    assert "proxy_buffering off" in found
    assert "proxy_cache off" in found
    assert "proxy_read_timeout 3600s" in found
    assert any(d.startswith("proxy_pass") and "kitchen_upstream" in d for d in found)
    assert any(d.startswith("set $kitchen_upstream http://kitchen:8000") for d in found)
    # Conserva las cabeceras de IP como el resto de rutas de la API.
    assert "proxy_set_header X-Real-IP $remote_addr" in found


def test_root_location_proxies_to_web():
    blocks = location_blocks(GATEWAY_CONF.read_text(encoding="utf-8"))
    root = blocks.get("/")
    assert root is not None, "falta location / (SPA)"
    found = directives(root)
    assert "set $web_upstream http://web:80" in found
    assert "proxy_pass $web_upstream" in found


def test_csp_header_present():
    conf = GATEWAY_CONF.read_text(encoding="utf-8")
    # El valor lleva ";" entre comillas: se busca la directiva entera, no se parte por ";".
    csp_directive = r'add_header\s+Content-Security-Policy\s+"' + re.escape(CSP) + r'"\s+always\s*;'
    assert re.search(csp_directive, server_level(conf))
    # Un add_header dentro de un location anula TODOS los del server en nginx: no debe haber ninguno.
    offenders = [name for name, body in location_blocks(conf).items() if "add_header" in body]
    assert offenders == []


def test_spa_fallback_configured():
    conf = SPA_CONF.read_text(encoding="utf-8")
    blocks = location_blocks(conf)
    assert "try_files $uri /index.html" in directives(blocks["/"])
    assets = directives(blocks["/assets/"])
    assert 'add_header Cache-Control "public, max-age=31536000, immutable"' in assets
    assert "try_files $uri =404" in assets
    index = directives(blocks["= /index.html"])
    assert 'add_header Cache-Control "no-cache"' in index


def test_web_image_and_service_wired():
    dockerfile = FRONTEND_DOCKERFILE.read_text(encoding="utf-8")
    assert re.search(r"^FROM nginx:1\.27-alpine AS web$", dockerfile, re.M)
    assert "COPY nginx.spa.conf /etc/nginx/conf.d/default.conf" in dockerfile
    assert "COPY --from=build /app/dist /usr/share/nginx/html" in dockerfile

    services = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]
    web = services["web"]
    assert web["build"] == {"context": "./frontend", "target": "web"}
    assert "ports" not in web, "el SPA solo se publica a través del gateway"
    assert web["networks"] == ["ryva_internal"]
    assert "web" in services["nginx"]["depends_on"]


def test_spa_sends_security_headers_without_gateway():
    """En Cloud Run `/` va directo del balanceador a `web`: el SPA debe traer sus propias cabeceras."""
    snippet = SPA_HEADERS.read_text(encoding="utf-8")
    csp_directive = r'add_header\s+Content-Security-Policy\s+"' + re.escape(CSP) + r'"\s+always\s*;'
    assert re.search(csp_directive, snippet)
    assert 'add_header X-Frame-Options "DENY" always' in directives(snippet)
    assert 'add_header X-Content-Type-Options "nosniff" always' in directives(snippet)
    assert 'add_header Referrer-Policy "strict-origin-when-cross-origin" always' in directives(snippet)

    conf = SPA_CONF.read_text(encoding="utf-8")
    assert SNIPPET_INCLUDE in directives(server_level(conf))
    # Un add_header propio en un location anula los heredados: ese location repite el include.
    for name, body in location_blocks(conf).items():
        if "add_header" in body:
            assert SNIPPET_INCLUDE in directives(body), f"location {name} pierde las cabeceras de seguridad"

    dockerfile = FRONTEND_DOCKERFILE.read_text(encoding="utf-8")
    assert "COPY nginx.security-headers.conf /etc/nginx/snippets/security-headers.conf" in dockerfile


def test_gateway_does_not_duplicate_spa_security_headers():
    root = directives(location_blocks(GATEWAY_CONF.read_text(encoding="utf-8"))["/"])
    for header in SECURITY_HEADERS:
        assert f"proxy_hide_header {header}" in root
