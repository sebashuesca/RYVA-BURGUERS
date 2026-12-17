"""Resolución de la IP del cliente: la cabecera del gateway solo vale si la conexión viene de un proxy confiable."""

import ipaddress
import logging
from collections.abc import Sequence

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


def resolve_client_ip(peer: str | None, forwarded: str | None, trusted: Sequence[IPNetwork]) -> str:
    """
    Usa `forwarded` (X-Real-IP) solo si el par TCP es una IP dentro de una red confiable y la
    cabecera es una IP válida; en cualquier otro caso, la IP del par (o "unknown").
    """
    peer_ip = _parse_ip(peer)
    if peer_ip is not None and any(peer_ip in network for network in trusted):
        forwarded_ip = _parse_ip(forwarded)
        if forwarded_ip is not None:
            return str(forwarded_ip)
    return peer or "unknown"
