"""Rutas de autenticación: login, perfil y rotación de contraseña."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from _common.auth import get_current_user_pending_ok
from _common.db import get_db
from _common.models import User

from ..schemas.auth import LoginIn, PasswordChangeIn, PendingUserOut, TokenOut, UserOut, to_me_out
from ..services import auth_service, password_service

router = APIRouter(tags=["identity"])


@router.post("/login", response_model=TokenOut)
def login(payload: LoginIn, db: Session = Depends(get_db)) -> TokenOut:
    return auth_service.login(db, str(payload.correo), payload.password)


@router.get("/me", response_model=UserOut | PendingUserOut)
def me(user: User = Depends(get_current_user_pending_ok)) -> UserOut | PendingUserOut:
    """Perfil completo; con rotación pendiente solo `id`, `role` y `must_change_password`."""
    return to_me_out(user)


@router.post("/password/change", response_model=TokenOut)
def change_password(
    payload: PasswordChangeIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user_pending_ok),
) -> TokenOut:
    return password_service.change_password(db, user.id, payload.current_password, payload.new_password)
