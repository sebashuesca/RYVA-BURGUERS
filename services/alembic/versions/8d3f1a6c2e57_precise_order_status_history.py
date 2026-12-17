"""microsecond ORDER_STATUS_HISTORY.fecha and (order_id, estado_nuevo) index for the KDS queue

Revision ID: 8d3f1a6c2e57
Revises: 5b2e7c1d9a40
Create Date: 2026-12-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "8d3f1a6c2e57"
down_revision: Union[str, None] = "5b2e7c1d9a40"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "ORDER_STATUS_HISTORY",
        "fecha",
        existing_type=sa.DateTime(),
        type_=mysql.DATETIME(fsp=6),
        existing_nullable=False,
    )
    op.create_index(
        "ix_order_status_history_order_estado",
        "ORDER_STATUS_HISTORY",
        ["order_id", "estado_nuevo"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_order_status_history_order_estado", table_name="ORDER_STATUS_HISTORY")
    op.alter_column(
        "ORDER_STATUS_HISTORY",
        "fecha",
        existing_type=mysql.DATETIME(fsp=6),
        type_=sa.DateTime(),
        existing_nullable=False,
    )
