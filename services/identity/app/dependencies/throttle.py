"""Dependencias HTTP del límite de intentos: cliente Redis por request e IP del cliente."""

import logging
import os
from collections.abc import Iterator
from functools import lru_cache

from fastapi import Request

from _common.messaging.redis_client import get_redis_client

from ..repositories.redis_attempt_store import RedisAttemptStore
from ..services.client_ip import ClientIpConfigError, load_client_ip_config, resolve_client_ip
from ..services.login_throttle import LoginThrottle

logger = logging.getLogger("ryva.identity.client_ip")


def get_login_throttle() -> Iterator[LoginThrottle]:
    client = get_redis_client()
    try:
        yield LoginThrottle(RedisAttemptStore(client))
    finally:
        client.close()


@lru_cache(maxsize=8)
def _ip_settings(raw_header: str | None, raw_hops: str | None, raw_cidrs: str | None) -> tuple | None:
    """Se valida una vez por valor del entorno. `None` = configuración inválida (el error se registra una vez)."""
    try:
        return load_client_ip_config(raw_header, raw_hops, raw_cidrs)
    except ClientIpConfigError as err:
        logger.error("Configuración de IP del cliente inválida; se usa la IP del par TCP: %s", err)
        return None


def get_client_ip(request: Request) -> str:
    """
    nginx fija `X-Real-IP` con `$remote_addr`; con `CLIENT_IP_HEADER=x-forwarded-for` (Cloud Run tras el
    balanceador de Google) se lee `X-Forwarded-For` contando `TRUSTED_PROXY_HOPS` desde la derecha.
    Solo se cree si la conexión llega desde una red de `TRUSTED_PROXY_CIDRS`; si no, la IP del socket.
    Con configuración inválida (que además impide arrancar) nunca se lee ninguna cabecera.
    """
    peer = request.client.host if request.client else None
    settings = _ip_settings(
        os.getenv("CLIENT_IP_HEADER"), os.getenv("TRUSTED_PROXY_HOPS"), os.getenv("TRUSTED_PROXY_CIDRS")
    )
    if settings is None:
        return peer or "unknown"
    source, hops, trusted = settings
    header_name = "X-Forwarded-For" if source == "x-forwarded-for" else "X-Real-IP"
    return resolve_client_ip(peer, request.headers.get(header_name), trusted, source=source, hops=hops)