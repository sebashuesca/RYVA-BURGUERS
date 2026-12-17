"""USERS.token_version: revocación de JWT por versión

Revision ID: a41c9e7b3d62
Revises: 8d3f1a6c2e57
Create Date: 2026-12-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a41c9e7b3d62"
down_revision: Union[str, None] = "8d3f1a6c2e57"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("USERS", sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("USERS", "token_version")
