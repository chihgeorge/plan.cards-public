"""add mcp_grants

Personal tokens for the Claude connector at /api/mcp. Only the token's
SHA-256 is stored. A plain CREATE TABLE, so it runs on SQLite and Postgres.

Revision ID: c6e2f8a4b913
Revises: b9d4f2e6a1c3
Create Date: 2026-12-09 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c6e2f8a4b913'
down_revision: Union[str, None] = 'b9d4f2e6a1c3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "mcp_grants",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("scopes", sa.String(100), nullable=False),
        sa.Column("profile_ids", sa.JSON(), nullable=True),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_mcp_grants_user_id", "mcp_grants", ["user_id"])
    op.create_index("ix_mcp_grants_token_hash", "mcp_grants", ["token_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_mcp_grants_token_hash", table_name="mcp_grants")
    op.drop_index("ix_mcp_grants_user_id", table_name="mcp_grants")
    op.drop_table("mcp_grants")
