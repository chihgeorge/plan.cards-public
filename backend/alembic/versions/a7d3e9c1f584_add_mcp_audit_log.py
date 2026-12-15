"""add mcp_audit_log

One row per record_credit_usage call from the Claude connector, refused
ones included; the daily write cap counts them. A plain CREATE TABLE, so it
runs on SQLite and Postgres.

Revision ID: a7d3e9c1f584
Revises: f2a6c8d4e731
Create Date: 2026-12-15 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a7d3e9c1f584'
down_revision: Union[str, None] = 'f2a6c8d4e731'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "mcp_audit_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("grant_id", sa.Integer(), sa.ForeignKey("mcp_grants.id", ondelete="SET NULL"), nullable=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("client_name", sa.String(200), nullable=False),
        sa.Column("tool", sa.String(50), nullable=False),
        sa.Column("benefit_id", sa.Integer(), sa.ForeignKey("card_benefits.id", ondelete="SET NULL"), nullable=True),
        sa.Column("benefit_name", sa.String(200), nullable=True),
        sa.Column("delta_cents", sa.Integer(), nullable=False),
        sa.Column("before_cents", sa.Integer(), nullable=True),
        sa.Column("after_cents", sa.Integer(), nullable=True),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("idempotency_key", sa.String(64), nullable=True),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("grant_id", "idempotency_key", name="uq_mcp_audit_log_grant_key"),
    )
    op.create_index("ix_mcp_audit_log_grant_id", "mcp_audit_log", ["grant_id"])
    op.create_index("ix_mcp_audit_log_user_id", "mcp_audit_log", ["user_id"])
    op.create_index("ix_mcp_audit_log_created_at", "mcp_audit_log", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_mcp_audit_log_created_at", table_name="mcp_audit_log")
    op.drop_index("ix_mcp_audit_log_user_id", table_name="mcp_audit_log")
    op.drop_index("ix_mcp_audit_log_grant_id", table_name="mcp_audit_log")
    op.drop_table("mcp_audit_log")
