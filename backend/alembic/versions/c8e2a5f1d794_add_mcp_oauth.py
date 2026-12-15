"""add MCP OAuth: clients, authorization requests, OAuth columns on mcp_grants

claude.ai connectors sign in with OAuth instead of a pasted token. Plain
CREATE TABLE and ADD COLUMN, so it runs on SQLite and Postgres.

Revision ID: c8e2a5f1d794
Revises: a7d3e9c1f584
Create Date: 2026-12-15 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c8e2a5f1d794'
down_revision: Union[str, None] = 'a7d3e9c1f584'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "mcp_oauth_clients",
        sa.Column("client_id", sa.String(64), primary_key=True),
        sa.Column("info", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_mcp_oauth_clients_created_at", "mcp_oauth_clients", ["created_at"])
    op.create_table(
        "mcp_oauth_requests",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("client_id", sa.String(64), sa.ForeignKey("mcp_oauth_clients.client_id", ondelete="CASCADE"), nullable=False),
        sa.Column("params", sa.JSON(), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("scopes", sa.String(100), nullable=True),
        sa.Column("code_hash", sa.String(64), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("code_hash", name="uq_mcp_oauth_requests_code_hash"),
    )
    op.add_column("mcp_grants", sa.Column("client_id", sa.String(64), nullable=True))
    op.add_column("mcp_grants", sa.Column("refresh_hash", sa.String(64), nullable=True))
    op.add_column("mcp_grants", sa.Column("access_expires_at", sa.DateTime(), nullable=True))
    op.create_index("ix_mcp_grants_refresh_hash", "mcp_grants", ["refresh_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_mcp_grants_refresh_hash", table_name="mcp_grants")
    with op.batch_alter_table("mcp_grants") as batch:
        batch.drop_column("access_expires_at")
        batch.drop_column("refresh_hash")
        batch.drop_column("client_id")
    op.drop_table("mcp_oauth_requests")
    op.drop_index("ix_mcp_oauth_clients_created_at", table_name="mcp_oauth_clients")
    op.drop_table("mcp_oauth_clients")
