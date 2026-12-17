"""Casos de uso de grupos de modificadores y modificadores."""

import uuid

from sqlalchemy.orm import Session

from _common.domain.errors import InvalidCommandError
from _common.models import Modifier, ModifierGroup

from ..repositories import catalog_repository as repo
from ..repositories.base import get_or_raise
from ..schemas.catalog import ModifierCreateIn, ModifierGroupCreateIn, ModifierGroupUpdateIn, ModifierUpdateIn
from .common import apply_updates, commit_or_conflict

GROUP_LABEL = "Grupo de modificadores"


def _ensure_min_max(minimo: int, maximo: int) -> None:
    if maximo < minimo:
        raise InvalidCommandError("maximo debe ser mayor o igual que minimo")


def list_groups(db: Session) -> list[ModifierGroup]:
    return repo.list_modifier_groups(db)


def list_modifiers(db: Session) -> list[Modifier]:
    return repo.list_modifiers(db)


def create_group(db: Session, payload: ModifierGroupCreateIn) -> ModifierGroup:
    _ensure_min_max(payload.minimo, payload.maximo)
    group = ModifierGroup(nombre=payload.nombre.strip(), minimo=payload.minimo, maximo=payload.maximo)
    db.add(group)
    db.commit()
    db.refresh(group)
    return group


def update_group(db: Session, group_id: uuid.UUID, payload: ModifierGroupUpdateIn) -> ModifierGroup:
    group = get_or_raise(db, ModifierGroup, group_id, GROUP_LABEL)
    updates = payload.model_dump(exclude_unset=True)
    _ensure_min_max(updates.get("minimo", group.minimo), updates.get("maximo", group.maximo))
    apply_updates(group, updates)
    db.commit()
    db.refresh(group)
    return group


def delete_group(db: Session, group_id: uuid.UUID) -> None:
    db.delete(get_or_raise(db, ModifierGroup, group_id, GROUP_LABEL))
    commit_or_conflict(db, "No se puede eliminar el grupo porque está referenciado en pedidos")


def create_modifier(db: Session, payload: ModifierCreateIn) -> Modifier:
    get_or_raise(db, ModifierGroup, payload.group_id, GROUP_LABEL)
    modifier = Modifier(group_id=payload.group_id, nombre=payload.nombre.strip(), precio_extra=payload.precio_extra)
    db.add(modifier)
    db.commit()
    db.refresh(modifier)
    return modifier


def update_modifier(db: Session, modifier_id: uuid.UUID, payload: ModifierUpdateIn) -> Modifier:
    modifier = get_or_raise(db, Modifier, modifier_id, "Modificador")
    updates = payload.model_dump(exclude_unset=True)
    if "group_id" in updates:
        get_or_raise(db, ModifierGroup, updates["group_id"], GROUP_LABEL)
    apply_updates(modifier, updates)
    db.commit()
    db.refresh(modifier)
    return modifier


def delete_modifier(db: Session, modifier_id: uuid.UUID) -> None:
    db.delete(get_or_raise(db, Modifier, modifier_id, "Modificador"))
    commit_or_conflict(db, "No se puede eliminar el modificador porque está referenciado en pedidos")
