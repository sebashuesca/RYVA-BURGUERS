"""Hashing Argon2id y generación de contraseñas iniciales de un solo uso."""

import secrets

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher(type=Type.ID)


def hash_password(plain_password: str) -> str:
    """Genera un hash Argon2id seguro para la contraseña del usuario."""
    if not plain_password or len(plain_password) < 8:
        raise ValueError("La contraseña debe tener al menos 8 caracteres")
    return _hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verifica una contraseña en texto plano contra su hash Argon2id."""
    try:
        return bool(_hasher.verify(password_hash, plain_password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        # Contraseña incorrecta o hash ilegible: credenciales inválidas, sin filtrar el motivo.
        return False


def generate_initial_password() -> str:
    """Contraseña aleatoria (24 caracteres URL-safe) para un alta que exige rotación."""
    return secrets.token_urlsafe(18)
