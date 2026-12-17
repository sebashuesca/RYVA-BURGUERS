"""Tipos de columna y utilidades de tiempo compartidos por los modelos."""

from datetime import datetime, timezone
import uuid

from sqlalchemy import CHAR, DateTime, TypeDecorator
from sqlalchemy.dialects import mysql


# DATETIME(6) en MariaDB: orden cronológico fiable de intentos y eventos del outbox.
PreciseDateTime = DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql", "mariadb")


def utcnow() -> datetime:
    """Retorna fecha/hora UTC naive compatible con DATETIME de MariaDB."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class UUIDType(TypeDecorator):
    """Tipo UUID portable respaldado por CHAR(36) en MariaDB y SQLite."""

    impl = CHAR(36)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return str(value)
        return str(uuid.UUID(str(value)))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return value
        return uuid.UUID(str(value))
