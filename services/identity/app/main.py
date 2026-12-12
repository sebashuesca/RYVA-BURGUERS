from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from _common.auth import authenticate_user, create_access_token, get_current_user
from _common.db import get_db
from _common.health import create_service_app
from _common.models import User
from _common.schemas import LoginIn, TokenOut, UserOut

app = create_service_app(
    service_name="identity",
    description="Servicio de autenticacion, usuarios y roles (JWT/Argon2id).",
    root_path="/api/identity",
)


@app.post("/login", response_model=TokenOut)
def login(payload: LoginIn, db: Session = Depends(get_db)) -> TokenOut:
    user = authenticate_user(db, str(payload.correo), payload.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales inválidas",
        )
    token = create_access_token(user)
    return TokenOut(
        access_token=token,
        role=user.role.nombre,
        user_id=user.id,
        nombre=user.nombre,
        must_change_password=user.must_change_password,
    )


@app.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut(
        id=user.id,
        role_id=user.role_id,
        role_nombre=user.role.nombre if user.role else None,
        nombre=user.nombre,
        correo=user.correo,
        activo=user.activo,
        must_change_password=user.must_change_password,
    )
