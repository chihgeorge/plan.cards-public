"""add cards.open_date_estimated and plaid_items.history_days

open_date_estimated is True when the daily bank sync guessed the open date from
the account's oldest transaction; editing the open date clears it.
history_days is the days_requested an Item was linked with (NULL for older
Items, which have 90). history_complete_at is when Plaid first reported the
full history; Items already synced are stamped with their last sync. Plain
ADD COLUMNs and an UPDATE, so they run on SQLite and Postgres.

Revision ID: e4b7d2a9c610
Revises: c3d9a5e8f217
Create Date: 2026-12-04 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'e4b7d2a9c610'
down_revision: Union[str, None] = 'c3d9a5e8f217'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "cards",
        sa.Column("open_date_estimated", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("plaid_items", sa.Column("history_days", sa.Integer(), nullable=True))
    op.add_column("plaid_items", sa.Column("history_complete_at", sa.DateTime(), nullable=True))
    # Items already synced had their history pull under the old rules.
    op.execute(
        "UPDATE plaid_items SET history_complete_at = last_synced_at "
        "WHERE transactions_cursor IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_column("plaid_items", "history_complete_at")
    op.drop_column("plaid_items", "history_days")
    op.drop_column("cards", "open_date_estimated")
