"""Adaptador HTTP de autenticación: dependencias FastAPI (Bearer JWT, RBAC y rotación obligatoria)."""

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .db import get_db
from .domain.errors import PasswordChangeRequired
from .models import User
from .repositories.user_repository import get_active_user_by_id
from .security.tokens import read_token_claims

_bearer = HTTPBearer(auto_error=False)


def resolve_user_from_token(token: str, db: Session) -> User | None:
    """Usuario activo dueño del token, o None si el token no vale o fue revocado (versión distinta)."""
    claims = read_token_claims(token)
    if claims is None:
        return None
    user = get_active_user_by_id(db, claims.user_id)
    # Un token de otra versión fue revocado (rotación de contraseña o edición por un admin).
    if user is None or claims.version != user.token_version:
        return None
    return user


PASSWORD_CHANGE_REQUIRED = "Debes cambiar tu contraseña antes de continuar"


def _ensure_password_rotated(user: User) -> User:
    if user.must_change_password:
        # Se lee de BD en cada request: el bloqueo aplica a todos los servicios y cae al rotar.
        raise PasswordChangeRequired(PASSWORD_CHANGE_REQUIRED)
    return user


def get_current_user_pending_ok(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    """
    JWT válido aunque la rotación esté pendiente. SOLO para completar la rotación
    (`POST /password/change`) y para `GET /me` en su forma mínima.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticación requerida",
        )
    user = resolve_user_from_token(credentials.credentials, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o usuario inactivo",
        )
    return user


def get_current_user(user: User = Depends(get_current_user_pending_ok)) -> User:
    """Exige JWT válido (401) y contraseña ya rotada (403 `password_change_required`)."""
    return _ensure_password_rotated(user)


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
    user = resolve_user_from_token(credentials.credentials, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o usuario inactivo",
        )
    # Un token pendiente de rotación nunca se degrada a anónimo: se bloquea igual.
    return _ensure_password_rotated(user)


def get_bearer_token(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> str | None:
    """Token Bearer crudo de la request (p. ej. para revalidar un stream largo). No lo valida."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        return None
    return credentials.credentials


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
