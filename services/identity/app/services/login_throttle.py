"""Límite de intentos fallidos de autenticación por cuenta e IP (sin dependencias HTTP ni Redis)."""

import hashlib
import logging
from typing import Protocol

from _common.domain.errors import TooManyAttempts

logger = logging.getLogger("ryva.identity.login_throttle")

TOO_MANY_ATTEMPTS = "Demasiados intentos. Intenta más tarde"


class AttemptStore(Protocol):
    def failures(self, key: str) -> int: ...

    def record_failure(self, key: str, window_seconds: int) -> None: ...

    def reset(self, key: str) -> None: ...


def throttle_key(correo: str, client_ip: str) -> str:
    """Clave opaca: el correo nunca se guarda en claro en el store."""
    return hashlib.sha256(f"{correo.strip().lower()}|{client_ip}".encode()).hexdigest()


def password_change_key(user_id: object) -> str:
    return hashlib.sha256(f"pwd|{user_id}".encode()).hexdigest()


class LoginThrottle:
    """
    Bloquea tras `max_failures` fallos dentro de `window_seconds`. Si el store falla,
    se registra un warning y se deja pasar (fail-open): el login nunca responde 500 por Redis.
    """

    def __init__(self, store: AttemptStore, *, max_failures: int = 5, window_seconds: int = 900) -> None:
        self._store = store
        self.max_failures = max_failures
        self.window_seconds = window_seconds

    def check(self, key: str) -> None:
        try:
            failures = self._store.failures(key)
        except Exception as exc:  # noqa: BLE001 - fail-open deliberado
            logger.warning("login throttle store unavailable: %s", type(exc).__name__)
            return
        if failures >= self.max_failures:
            raise TooManyAttempts(TOO_MANY_ATTEMPTS, retry_after=self.window_seconds)

    def on_failure(self, key: str) -> None:
        try:
            self._store.record_failure(key, self.window_seconds)
        except Exception as exc:  # noqa: BLE001 - fail-open deliberado
            logger.warning("login throttle store unavailable: %s", type(exc).__name__)

    def on_success(self, key: str) -> None:
        try:
            self._store.reset(key)
        except Exception as exc:  # noqa: BLE001 - fail-open deliberado
            logger.warning("login throttle store unavailable: %s", type(exc).__name__)
