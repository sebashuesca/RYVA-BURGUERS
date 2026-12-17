"""ORDERS.tracking_token_hash: acceso público a pedidos por token de seguimiento

Revision ID: c7e2f49a1b85
Revises: a41c9e7b3d62
Create Date: 2026-12-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c7e2f49a1b85"
down_revision: Union[str, None] = "a41c9e7b3d62"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Pedidos anteriores quedan sin hash: solo los ven su dueño o el personal.
    op.add_column("ORDERS", sa.Column("tracking_token_hash", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("ORDERS", "tracking_token_hash")
