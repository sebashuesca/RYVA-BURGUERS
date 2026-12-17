"""Dependencias HTTP del límite de intentos: cliente Redis por request e IP del cliente."""

from collections.abc import Iterator

from fastapi import Request

from _common.messaging.redis_client import get_redis_client

from ..repositories.redis_attempt_store import RedisAttemptStore
from ..services.login_throttle import LoginThrottle


def get_login_throttle() -> Iterator[LoginThrottle]:
    client = get_redis_client()
    try:
        yield LoginThrottle(RedisAttemptStore(client))
    finally:
        client.close()


def get_client_ip(request: Request) -> str:
    """nginx fija `X-Real-IP` con `$remote_addr`; sin gateway se usa la IP del socket."""
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip.strip()
    return request.client.host if request.client else "unknown"
