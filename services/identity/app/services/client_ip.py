"""Resolución de la IP del cliente: la cabecera del gateway solo vale si la conexión viene de un proxy confiable."""

import ipaddress
import logging
from collections.abc import Sequence
from typing import Literal

logger = logging.getLogger("ryva.identity.client_ip")

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


def _parse_ip(value: str | None) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    if not value:
        return None
    try:
        return ipaddress.ip_address(value.strip())
    except ValueError:
        return None


def parse_trusted_cidrs(raw: str | None) -> list[IPNetwork]:
    """CIDRs separados por comas; vacío = no se confía en ninguno. Los inválidos se ignoran con warning."""
    networks: list[IPNetwork] = []
    for item in (raw or "").split(","):
        cidr = item.strip()
        if not cidr:
            continue
        try:
            networks.append(ipaddress.ip_network(cidr, strict=False))
        except ValueError:
            logger.warning("TRUSTED_PROXY_CIDRS: CIDR inválido ignorado: %s", cidr)
    return networks


class ClientIpConfigError(ValueError):
    """Configuración de IP del cliente inválida: el servicio no debe arrancar con ella."""


def parse_ip_source(raw: str | None) -> Literal["x-real-ip", "x-forwarded-for"]:
    """`CLIENT_IP_HEADER`: vacío o ausente = `x-real-ip`; un valor desconocido es un error (nunca se adivina)."""
    value = (raw or "").strip().lower()
    if value in ("", "x-real-ip"):
        return "x-real-ip"
    if value == "x-forwarded-for":
        return "x-forwarded-for"
    raise ClientIpConfigError(f"CLIENT_IP_HEADER desconocido: {raw!r} (usa x-real-ip o x-forwarded-for)")


def parse_proxy_hops(raw: str | None) -> int:
    """`TRUSTED_PROXY_HOPS`: entero >= 1; ausente o vacío = 1; cualquier otro valor es un error."""
    value = (raw or "").strip()
    if not value:
        return 1
    try:
        hops = int(value)
    except ValueError:
        hops = 0
    if hops < 1:
        raise ClientIpConfigError(f"TRUSTED_PROXY_HOPS inválido: {raw!r} (entero >= 1)")
    return hops


def load_client_ip_config(
    raw_header: str | None, raw_hops: str | None, raw_cidrs: str | None
) -> tuple[Literal["x-real-ip", "x-forwarded-for"], int, tuple[IPNetwork, ...]]:
    """
    Valida y devuelve `(cabecera, saltos, redes confiables)`. Confiar en cualquier par (prefijo /0)
    solo tiene sentido con `x-forwarded-for` tras el balanceador: con `x-real-ip` el cliente fijaría
    su propia IP y se saltaría el límite de login, así que también es un error.
    """
    source = parse_ip_source(raw_header)
    hops = parse_proxy_hops(raw_hops)
    trusted = tuple(parse_trusted_cidrs(raw_cidrs))
    if source == "x-real-ip" and any(network.prefixlen == 0 for network in trusted):
        raise ClientIpConfigError(
            "TRUSTED_PROXY_CIDRS confía en cualquier IP pero CLIENT_IP_HEADER no es x-forwarded-for"
        )
    return source, hops, trusted

def client_ip_from_forwarded_for(header: str | None, hops: int) -> str | None:
    """
    Entrada `hops`-ésima de `X-Forwarded-For` contando desde la derecha (la izquierda la controla el cliente).
    `None` si hay menos entradas o la entrada no es una IP válida.
    """
    if not header or hops < 1:
        return None
    entries = [entry.strip() for entry in header.split(",")]
    if len(entries) < hops:
        return None
    ip = _parse_ip(entries[-hops])
    return str(ip) if ip is not None else None


def resolve_client_ip(
    peer: str | None,
    forwarded: str | None,
    trusted: Sequence[IPNetwork],
    *,
    source: Literal["x-real-ip", "x-forwarded-for"] = "x-real-ip",
    hops: int = 1,
) -> str:
    """
    Usa `forwarded` (X-Real-IP, o X-Forwarded-For con `hops`) solo si el par TCP es una IP dentro de una
    red confiable y la cabecera aporta una IP válida; en cualquier otro caso, la IP del par (o "unknown").
    """
    peer_ip = _parse_ip(peer)
    if peer_ip is not None and any(peer_ip in network for network in trusted):
        if source == "x-forwarded-for":
            forwarded_ip = client_ip_from_forwarded_for(forwarded, hops)
            if forwarded_ip is not None:
                return forwarded_ip
        else:
            real_ip = _parse_ip(forwarded)
            if real_ip is not None:
                return str(real_ip)
    return peer or "unknown"
