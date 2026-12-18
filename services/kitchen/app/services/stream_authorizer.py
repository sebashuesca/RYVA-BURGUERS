"""Revalidación periódica de la sesión dueña de un stream SSE de cocina (revocación a mitad de stream)."""

import asyncio
from collections.abc import Awaitable, Callable

from _common.auth import resolve_user_from_token
from _common.db import SessionLocal


def _session_still_valid(raw_token: str, allowed_roles: frozenset[str]) -> bool:
    # Sesión propia y corta: la del request ya se cerró y el stream puede durar horas.
    with SessionLocal() as db:
        user = resolve_user_from_token(raw_token, db)
        if user is None or user.must_change_password:
            return False
        role_name = user.role.nombre if user.role else None
        return role_name in allowed_roles


def make_stream_authorizer(raw_token: str, allowed_roles: frozenset[str]) -> Callable[[], Awaitable[bool]]:
    """
    `False` si el token ya no vale, el usuario no está activo, tiene rotación pendiente o perdió el rol.
    Un hilo a la vez: si la consulta anterior sigue colgada, falla con `TimeoutError` sin abrir otro.
    """
    in_flight: asyncio.Future[bool] | None = None

    async def still_authorized() -> bool:
        nonlocal in_flight
        if in_flight is not None and not in_flight.done():
            raise TimeoutError("la revalidación anterior del stream KDS sigue en curso")
        # La consulta es bloqueante (PyMySQL): se ejecuta fuera del event loop.
        in_flight = asyncio.ensure_future(asyncio.to_thread(_session_still_valid, raw_token, allowed_roles))
        # `shield`: si el llamador corta por timeout, el futuro sigue vivo hasta que el hilo termine.
        return await asyncio.shield(in_flight)

    return still_authorized
