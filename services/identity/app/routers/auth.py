"""Rutas de autenticación: login, perfil y rotación de contraseña."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from _common.auth import get_current_user_pending_ok
from _common.db import get_db
from _common.models import User

from ..dependencies.throttle import get_client_ip, get_login_throttle
from ..schemas.auth import LoginIn, PasswordChangeIn, PendingUserOut, TokenOut, UserOut, to_me_out
from ..services import auth_service, password_service
from ..services.login_throttle import LoginThrottle

router = APIRouter(tags=["identity"])


@router.post("/login", response_model=TokenOut)
def login(
    payload: LoginIn,
    db: Session = Depends(get_db),
    throttle: LoginThrottle = Depends(get_login_throttle),
    client_ip: str = Depends(get_client_ip),
) -> TokenOut:
    return auth_service.login(db, str(payload.correo), payload.password, throttle=throttle, client_ip=client_ip)


@router.get("/me", response_model=UserOut | PendingUserOut)
def me(user: User = Depends(get_current_user_pending_ok)) -> UserOut | PendingUserOut:
    """Perfil completo; con rotación pendiente solo `id`, `role` y `must_change_password`."""
    return to_me_out(user)


@router.post("/password/change", response_model=TokenOut)
def change_password(
    payload: PasswordChangeIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user_pending_ok),
    throttle: LoginThrottle = Depends(get_login_throttle),
) -> TokenOut:
    return password_service.change_password(
        db, user.id, payload.current_password, payload.new_password, throttle=throttle
    )
