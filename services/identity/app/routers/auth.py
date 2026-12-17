"""Rutas de autenticación: login y perfil del usuario autenticado."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from _common.auth import get_current_user
from _common.db import get_db
from _common.models import User

from ..schemas.auth import LoginIn, TokenOut, UserOut, to_user_out
from ..services import auth_service

router = APIRouter(tags=["identity"])


@router.post("/login", response_model=TokenOut)
def login(payload: LoginIn, db: Session = Depends(get_db)) -> TokenOut:
    return auth_service.login(db, str(payload.correo), payload.password)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return to_user_out(user)
