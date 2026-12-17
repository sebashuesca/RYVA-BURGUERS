"""Política de sesiones: revocar los tokens emitidos con una versión anterior (lógica pura)."""

from typing import Protocol


class _Versioned(Protocol):
    token_version: int


def bump_token_version(user: _Versioned) -> None:
    """Invalida todos los JWT ya emitidos para el usuario (el claim `ver` dejará de coincidir)."""
    user.token_version += 1
