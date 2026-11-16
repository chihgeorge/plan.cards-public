"""add bank_accounts table

One row per bank account, with its opening bonus stored inline. A new leaf
table, so no batch rebuild of a parent table is needed (see b62f8a03d1e5).

Revision ID: d1a7c3e9f042
Revises: c8f1a52d90b7
Create Date: 2026-11-16 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd1a7c3e9f042'
down_revision: Union[str, None] = 'c8f1a52d90b7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "bank_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("profile_id", sa.Integer(), nullable=False),
        sa.Column("bank", sa.String(length=100), nullable=False),
        sa.Column("account_name", sa.String(length=200), nullable=False),
        sa.Column("account_type", sa.String(length=20), nullable=False),
        sa.Column("last_digits", sa.String(length=5), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("open_date", sa.Date(), nullable=True),
        sa.Column("close_date", sa.Date(), nullable=True),
        sa.Column("monthly_fee", sa.Integer(), nullable=True),
        sa.Column("fee_waiver_notes", sa.Text(), nullable=True),
        sa.Column("bonus_amount", sa.Integer(), nullable=True),
        sa.Column("bonus_requirement", sa.Text(), nullable=True),
        sa.Column("bonus_deadline", sa.Date(), nullable=True),
        sa.Column("bonus_earned", sa.Boolean(), nullable=False),
        sa.Column("bonus_missed", sa.Boolean(), nullable=False),
        sa.Column("bonus_received_date", sa.Date(), nullable=True),
        sa.Column("earliest_close_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["profile_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_bank_accounts_profile_id", "bank_accounts", ["profile_id"])


def downgrade() -> None:
    op.drop_index("ix_bank_accounts_profile_id", table_name="bank_accounts")
    op.drop_table("bank_accounts")
