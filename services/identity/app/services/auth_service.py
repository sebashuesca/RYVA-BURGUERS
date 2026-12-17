"""Caso de uso de inicio de sesión."""

from sqlalchemy.orm import Session

from _common.domain.errors import AuthenticationError
from _common.models import User
from _common.repositories.user_repository import get_active_user_by_email
from _common.security.passwords import verify_password
from _common.security.tokens import create_access_token

from ..schemas.auth import TokenOut
from .login_throttle import LoginThrottle, throttle_key

INVALID_CREDENTIALS = "Credenciales inválidas"


def issue_token(user: User) -> TokenOut:
    return TokenOut(
        access_token=create_access_token(user),
        role=user.role.nombre,
        user_id=user.id,
        nombre=user.nombre,
        must_change_password=user.must_change_password,
    )


def login(db: Session, correo: str, password: str, *, throttle: LoginThrottle, client_ip: str) -> TokenOut:
    """
    Emite un JWT para un usuario activo; cualquier fallo responde el mismo mensaje genérico.
    Cada intento se reserva antes de consultar la BD; tras demasiados intentos sin éxito para
    (correo, IP) responde 429 aunque la contraseña sea correcta. El éxito reinicia el contador.
    """
    key = throttle_key(correo, client_ip)
    throttle.reserve(key)
    user = get_active_user_by_email(db, correo)
    if user is None or not verify_password(password, user.password_hash):
        raise AuthenticationError(INVALID_CREDENTIALS)
    throttle.on_success(key)
    return issue_token(user)
