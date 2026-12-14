"""add card_benefits.auto_deposited

True for a credit the issuer deposits by itself into the owner's own account
(Uber Cash, Bilt Cash): it counts as fully used every period. Copied from the
card template's `auto_deposited`. Template sync skips cards already on the
current template version, so existing template credits are backfilled here by
name. A plain ADD COLUMN and UPDATE, so it runs on SQLite and Postgres.

Revision ID: f2a6c8d4e731
Revises: c6e2f8a4b913
Create Date: 2026-12-14 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'f2a6c8d4e731'
down_revision: Union[str, None] = 'c6e2f8a4b913'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The template credits flagged `auto_deposited: true` when this migration was written.
AUTO_DEPOSITED_NAMES = ("Uber Cash", "Bilt Cash Benefit", "DoorDash Credit", "Lyft Credit")


def upgrade() -> None:
    op.add_column(
        "card_benefits",
        sa.Column("auto_deposited", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    benefits = sa.table(
        "card_benefits",
        sa.column("benefit_name", sa.String),
        sa.column("from_template", sa.Boolean),
        sa.column("auto_deposited", sa.Boolean),
    )
    op.execute(
        benefits.update()
        .where(benefits.c.from_template == sa.true())
        .where(benefits.c.benefit_name.in_(AUTO_DEPOSITED_NAMES))
        .values(auto_deposited=True)
    )


def downgrade() -> None:
    op.drop_column("card_benefits", "auto_deposited")
