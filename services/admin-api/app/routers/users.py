"""Rutas de usuarios y roles."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from _common.db import get_db

from ..dependencies.auth import require_admin
from ..repositories import user_repository as repo
from ..schemas.users import RoleOut, UserCreateIn, UserOut, UserUpdateIn, to_user_out
from ..services import user_service as svc

router = APIRouter(tags=["admin: usuarios"], dependencies=[Depends(require_admin)])


@router.get("/roles", response_model=list[RoleOut])
def list_roles(db: Session = Depends(get_db)) -> list[RoleOut]:
    return [RoleOut.model_validate(r) for r in repo.list_roles(db)]


@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db)) -> list[UserOut]:
    return [to_user_out(u) for u in repo.list_users(db)]


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(payload: UserCreateIn, db: Session = Depends(get_db)) -> UserOut:
    return to_user_out(svc.create_user(db, payload))


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: uuid.UUID, payload: UserUpdateIn, db: Session = Depends(get_db)) -> UserOut:
    return to_user_out(svc.update_user(db, user_id, payload))
