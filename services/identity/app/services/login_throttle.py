"""Límite de intentos fallidos de autenticación por cuenta e IP (sin dependencias HTTP ni Redis)."""

import hashlib
import logging
from typing import Protocol

from _common.domain.errors import TooManyAttempts

logger = logging.getLogger("ryva.identity.login_throttle")

TOO_MANY_ATTEMPTS = "Demasiados intentos. Intenta más tarde"


class AttemptStore(Protocol):
    def register_attempt(self, key: str, window_seconds: int) -> int:
        """Reserva atómicamente un intento y devuelve el total en la ventana, incluido este."""
        ...

    def ttl_seconds(self, key: str) -> int | None:
        """Segundos restantes de la ventana, o None si se desconocen."""
        ...

    def reset(self, key: str) -> None: ...


def throttle_key(correo: str, client_ip: str) -> str:
    """Clave opaca: el correo nunca se guarda en claro en el store."""
    return hashlib.sha256(f"{correo.strip().lower()}|{client_ip}".encode()).hexdigest()


def password_change_key(user_id: object) -> str:
    return hashlib.sha256(f"pwd|{user_id}".encode()).hexdigest()


class LoginThrottle:
    """
    Cada intento se reserva ANTES de verificar credenciales; el intento número `max_failures + 1`
    dentro de `window_seconds` (sin éxito intermedio que reinicie) recibe 429. Decidir con el total
    reservado, no con una lectura previa, evita que peticiones concurrentes se cuelen.
    Si el store falla, se registra un warning y se deja pasar (fail-open): nunca 500 por Redis.
    """

    def __init__(self, store: AttemptStore, *, max_failures: int = 5, window_seconds: int = 900) -> None:
        self._store = store
        self.max_failures = max_failures
        self.window_seconds = window_seconds

    def reserve(self, key: str) -> None:
        try:
            attempts = self._store.register_attempt(key, self.window_seconds)
        except Exception as exc:  # noqa: BLE001 - fail-open deliberado
            logger.warning("login throttle store unavailable: %s", type(exc).__name__)
            return
        if attempts > self.max_failures:
            raise TooManyAttempts(TOO_MANY_ATTEMPTS, retry_after=self._retry_after(key))

    def _retry_after(self, key: str) -> int:
        """TTL real de la ventana (mínimo 1 s); si el store no lo sabe o falla, la ventana completa."""
        try:
            remaining = self._store.ttl_seconds(key)
        except Exception as exc:  # noqa: BLE001 - fail-open deliberado
            logger.warning("login throttle store unavailable: %s", type(exc).__name__)
            return self.window_seconds
        if remaining is None:
            return self.window_seconds
        return max(1, min(remaining, self.window_seconds))

    def on_success(self, key: str) -> None:
        try:
            self._store.reset(key)
        except Exception as exc:  # noqa: BLE001 - fail-open deliberado
            logger.warning("login throttle store unavailable: %s", type(exc).__name__)
