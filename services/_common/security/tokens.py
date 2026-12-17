"""Emisión y lectura de JWT. Configuración exclusivamente desde el entorno (.env)."""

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
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm=algorithm)


def read_user_id(token: str) -> uuid.UUID | None:
    """Devuelve el `sub` de un token válido, o None si está mal formado, vencido o mal firmado."""
    try:
        secret, algorithm, _ = _jwt_settings()
        payload = jwt.decode(token, secret, algorithms=[algorithm])
        return uuid.UUID(str(payload["sub"]))
    except (jwt.PyJWTError, ValueError, KeyError, RuntimeError):
        return None
