"""add benefit_usage_periods

One row per ended benefit period with what it had used, written when the
period rolls over, so a year's credit total survives the reset. A plain
CREATE TABLE, so it runs on SQLite and Postgres.

Revision ID: a8f3c1d6e925
Revises: e4b7d2a9c610
Create Date: 2026-12-08 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'a8f3c1d6e925'
down_revision: Union[str, None] = 'e4b7d2a9c610'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "benefit_usage_periods",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "benefit_id",
            sa.Integer(),
            sa.ForeignKey("card_benefits.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("amount_used", sa.Integer(), nullable=False),
        sa.UniqueConstraint("benefit_id", "period_start"),
    )
    op.create_index("ix_benefit_usage_periods_benefit_id", "benefit_usage_periods", ["benefit_id"])


def downgrade() -> None:
    op.drop_index("ix_benefit_usage_periods_benefit_id", table_name="benefit_usage_periods")
    op.drop_table("benefit_usage_periods")
