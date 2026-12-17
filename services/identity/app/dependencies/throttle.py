"""Dependencias HTTP del límite de intentos: cliente Redis por request e IP del cliente."""

import os
from collections.abc import Iterator
from functools import lru_cache

from fastapi import Request

from _common.messaging.redis_client import get_redis_client

from ..repositories.redis_attempt_store import RedisAttemptStore
from ..services.client_ip import parse_trusted_cidrs, resolve_client_ip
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


def get_client_ip(request: Request) -> str:
    """
    nginx fija `X-Real-IP` con `$remote_addr`; solo se cree si la conexión llega desde una red
    listada en `TRUSTED_PROXY_CIDRS`. En otro caso se usa la IP del socket.
    """
    trusted = _trusted_networks(os.getenv("TRUSTED_PROXY_CIDRS"))
    peer = request.client.host if request.client else None
    return resolve_client_ip(peer, request.headers.get("X-Real-IP"), trusted)
