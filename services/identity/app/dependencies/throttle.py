"""Dependencias HTTP del límite de intentos: cliente Redis por request e IP del cliente."""

import os
from collections.abc import Iterator
from functools import lru_cache

from fastapi import Request

from _common.messaging.redis_client import get_redis_client

from ..repositories.redis_attempt_store import RedisAttemptStore
from ..services.client_ip import parse_ip_source, parse_proxy_hops, parse_trusted_cidrs, resolve_client_ip
from ..services.login_throttle import LoginThrottle


def get_login_throttle() -> Iterator[LoginThrottle]:
    client = get_redis_client()
    try:
        yield LoginThrottle(RedisAttemptStore(client))
    finally:
        client.close()


@lru_cache(maxsize=8)
def _trusted_networks(raw: str | None) -> tuple:
    """Se parsea una vez por valor del entorno (el warning de un CIDR inválido no se repite por request)."""
    return tuple(parse_trusted_cidrs(raw))


@lru_cache(maxsize=8)
def _ip_settings(raw_header: str | None, raw_hops: str | None) -> tuple[str, int]:
    """Cabecera y saltos se validan una vez por valor del entorno (los warnings no se repiten por request)."""
    return parse_ip_source(raw_header), parse_proxy_hops(raw_hops)


def get_client_ip(request: Request) -> str:
    """
    nginx fija `X-Real-IP` con `$remote_addr`; con `CLIENT_IP_HEADER=x-forwarded-for` (Cloud Run tras el
    balanceador de Google) se lee `X-Forwarded-For` contando `TRUSTED_PROXY_HOPS` desde la derecha.
    Solo se cree si la conexión llega desde una red de `TRUSTED_PROXY_CIDRS`; si no, la IP del socket.
    """
    trusted = _trusted_networks(os.getenv("TRUSTED_PROXY_CIDRS"))
    source, hops = _ip_settings(os.getenv("CLIENT_IP_HEADER"), os.getenv("TRUSTED_PROXY_HOPS"))
    header_name = "X-Forwarded-For" if source == "x-forwarded-for" else "X-Real-IP"
    peer = request.client.host if request.client else None
    return resolve_client_ip(peer, request.headers.get(header_name), trusted, source=source, hops=hops)
