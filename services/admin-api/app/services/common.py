"""Utilidades de unidad de trabajo compartidas por los casos de uso de Admin API."""

from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from _common.domain.errors import ConflictError


def apply_updates(entity: Any, updates: dict[str, Any]) -> None:
    """Aplica un PATCH parcial recortando espacios de los textos."""
    for field, value in updates.items():
        setattr(entity, field, value.strip() if isinstance(value, str) else value)


def commit_or_conflict(db: Session, conflict_message: str) -> None:
    """Confirma la transacción; una violación de unicidad/FK se traduce a ConflictError (409)."""
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(conflict_message) from exc
