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


def parse_ip_source(raw: str | None) -> Literal["x-real-ip", "x-forwarded-for"]:
    """`CLIENT_IP_HEADER`: vacío o ausente = `x-real-ip`; un valor desconocido cae a `x-real-ip` con warning."""
    value = (raw or "").strip().lower()
    if value in ("", "x-real-ip"):
        return "x-real-ip"
    if value == "x-forwarded-for":
        return "x-forwarded-for"
    logger.warning("CLIENT_IP_HEADER desconocido (%s); se usa x-real-ip", raw)
    return "x-real-ip"


def parse_proxy_hops(raw: str | None) -> int:
    """`TRUSTED_PROXY_HOPS`: entero >= 1; ausente = 1; inválido o < 1 = 1 con warning."""
    value = (raw or "").strip()
    if not value:
        return 1
    try:
        hops = int(value)
    except ValueError:
        hops = 0
    if hops < 1:
        logger.warning("TRUSTED_PROXY_HOPS inválido (%s); se usa 1", raw)
        return 1
    return hops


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
