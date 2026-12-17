"""outbox FIFO (creado_en) and microsecond notification attempt timestamps

Revision ID: 5b2e7c1d9a40
Revises: cf996b39dd43
Create Date: 2026-12-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = "5b2e7c1d9a40"
down_revision: Union[str, None] = "cf996b39dd43"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "NOTIFICATION_ATTEMPTS",
        "fecha",
        existing_type=sa.DateTime(),
        type_=mysql.DATETIME(fsp=6),
        existing_nullable=False,
    )
    op.add_column(
        "OUTBOX_EVENTS",
        sa.Column(
            "creado_en",
            mysql.DATETIME(fsp=6),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(6)"),
        ),
    )
    op.create_index("ix_outbox_pending_fifo", "OUTBOX_EVENTS", ["procesado_en", "creado_en"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_outbox_pending_fifo", table_name="OUTBOX_EVENTS")
    op.drop_column("OUTBOX_EVENTS", "creado_en")
    op.alter_column(
        "NOTIFICATION_ATTEMPTS",
        "fecha",
        existing_type=mysql.DATETIME(fsp=6),
        type_=sa.DateTime(),
        existing_nullable=False,
    )
