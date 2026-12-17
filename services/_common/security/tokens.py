"""Emisión y lectura de JWT. Configuración exclusivamente desde el entorno (.env)."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os
import uuid

import jwt

from ..models import User


def _jwt_settings() -> tuple[str, str, int]:
    secret = os.getenv("JWT_SECRET_KEY", "")
    if len(secret) < 24:
        raise RuntimeError("JWT_SECRET_KEY debe configurarse con al menos 24 caracteres")
    algorithm = os.getenv("JWT_ALGORITHM", "HS256")
    expire_minutes = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))
    return secret, algorithm, expire_minutes


def create_access_token(user: User) -> str:
    """Emite un JWT firmado con identificador de usuario y rol."""
    secret, algorithm, expire_minutes = _jwt_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "role": user.role.nombre if user.role else "",
        "ver": user.token_version,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm=algorithm)


@dataclass(frozen=True)
class TokenClaims:
    user_id: uuid.UUID
    version: int


def read_token_claims(token: str) -> TokenClaims | None:
    """Devuelve `sub` y `ver` de un token válido, o None si está mal formado, vencido o mal firmado.

    Un token sin `ver` (emitido antes de la revocación por versión) cuenta como versión 0.
    """
    try:
        secret, algorithm, _ = _jwt_settings()
        payload = jwt.decode(token, secret, algorithms=[algorithm])
        return TokenClaims(user_id=uuid.UUID(str(payload["sub"])), version=int(payload.get("ver", 0)))
    except (jwt.PyJWTError, ValueError, TypeError, KeyError, RuntimeError):
        return None
