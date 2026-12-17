from datetime import datetime, timedelta, timezone
import os
import uuid
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload
from .db import get_db
from .models import User

_hasher = PasswordHasher(type=Type.ID)
_bearer = HTTPBearer(auto_error=False)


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


def authenticate_user(db: Session, correo: str, password: str) -> User | None:
    """Autentica un usuario activo por correo y contraseña Argon2id."""
    user = db.scalar(
        select(User)
        .options(joinedload(User.role))
        .where(User.correo == correo.strip().lower(), User.activo.is_(True))
    )
    if not user or not verify_password(password, user.password_hash):
        return None
    return user


def _resolve_user_from_token(token: str, db: Session) -> User | None:
    try:
        secret, algorithm, _ = _jwt_settings()
        payload = jwt.decode(token, secret, algorithms=[algorithm])
        user_id = uuid.UUID(str(payload["sub"]))
    except (jwt.PyJWTError, ValueError, KeyError, RuntimeError):
        return None

    user = db.scalar(
        select(User)
        .options(joinedload(User.role))
        .where(User.id == user_id, User.activo.is_(True))
    )
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    """Exige un JWT válido en Authorization: Bearer <token>; retorna 401 si falta o es inválido."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticación requerida",
        )
    user = _resolve_user_from_token(credentials.credentials, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o usuario inactivo",
        )
    return user


def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User | None:
    """Resuelve el usuario autenticado si se envía token Bearer válido; retorna None si es anónimo."""
    if credentials is None:
        return None
    if credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Esquema de autorización inválido",
        )
    user = _resolve_user_from_token(credentials.credentials, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o usuario inactivo",
        )
    return user


def require_roles(*allowed_roles: str):
    """Dependencia RBAC: exige rol explícito en servidor (403 si el rol no está autorizado)."""

    def _dependency(user: User = Depends(get_current_user)) -> User:
        role_name = user.role.nombre if user.role else None
        if role_name not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Permisos insuficientes para esta operación",
            )
        return user

    return _dependency
