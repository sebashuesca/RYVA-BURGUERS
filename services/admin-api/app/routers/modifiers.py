"""Rutas de grupos de modificadores y modificadores."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from _common.db import get_db

from ..dependencies.auth import require_admin
from ..repositories import catalog_repository as repo
from ..schemas.catalog import (
    ModifierCreateIn,
    ModifierGroupCreateIn,
    ModifierGroupOut,
    ModifierGroupUpdateIn,
    ModifierOut,
    ModifierUpdateIn,
)
from ..services import modifier_service as svc

router = APIRouter(tags=["admin: modificadores"], dependencies=[Depends(require_admin)])


@router.get("/modifier-groups", response_model=list[ModifierGroupOut])
def list_modifier_groups(db: Session = Depends(get_db)) -> list[ModifierGroupOut]:
    return [ModifierGroupOut.model_validate(g) for g in repo.list_modifier_groups(db)]


@router.post("/modifier-groups", response_model=ModifierGroupOut, status_code=status.HTTP_201_CREATED)
def create_modifier_group(payload: ModifierGroupCreateIn, db: Session = Depends(get_db)) -> ModifierGroupOut:
    return ModifierGroupOut.model_validate(svc.create_group(db, payload))


@router.patch("/modifier-groups/{group_id}", response_model=ModifierGroupOut)
def update_modifier_group(
    group_id: uuid.UUID, payload: ModifierGroupUpdateIn, db: Session = Depends(get_db)
) -> ModifierGroupOut:
    return ModifierGroupOut.model_validate(svc.update_group(db, group_id, payload))


@router.delete("/modifier-groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_modifier_group(group_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    svc.delete_group(db, group_id)


@router.get("/modifiers", response_model=list[ModifierOut])
def list_modifiers(db: Session = Depends(get_db)) -> list[ModifierOut]:
    return [ModifierOut.model_validate(m) for m in repo.list_modifiers(db)]


@router.post("/modifiers", response_model=ModifierOut, status_code=status.HTTP_201_CREATED)
def create_modifier(payload: ModifierCreateIn, db: Session = Depends(get_db)) -> ModifierOut:
    return ModifierOut.model_validate(svc.create_modifier(db, payload))


@router.patch("/modifiers/{modifier_id}", response_model=ModifierOut)
def update_modifier(modifier_id: uuid.UUID, payload: ModifierUpdateIn, db: Session = Depends(get_db)) -> ModifierOut:
    return ModifierOut.model_validate(svc.update_modifier(db, modifier_id, payload))


@router.delete("/modifiers/{modifier_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_modifier(modifier_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    svc.delete_modifier(db, modifier_id)
