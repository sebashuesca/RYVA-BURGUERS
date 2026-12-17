"""Acceso genérico por clave primaria."""

import uuid
from typing import TypeVar

from sqlalchemy.orm import Session

from _common.domain.errors import NotFoundError

T = TypeVar("T")


def get_or_raise(db: Session, model: type[T], entity_id: uuid.UUID, label: str) -> T:
    """Devuelve la entidad o lanza NotFoundError con el texto histórico `'<label> no encontrado'`."""
    entity = db.get(model, entity_id)
    if entity is None:
        raise NotFoundError(f"{label} no encontrado")
    return entity
