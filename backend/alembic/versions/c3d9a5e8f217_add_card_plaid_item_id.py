"""add cards.plaid_item_id

Records which bank connection a linked card belongs to, so disconnecting a
bank can clear exactly its cards' links. Plain ADD COLUMN, no batch rebuild
of `cards` (see b7e4f1c9a2d8), and no foreign key: SQLite cannot add one
with ADD COLUMN. The code clears it on disconnect, and deleting a profile
deletes its cards and connections together. Already-linked cards are
backfilled below. Runs unchanged on Postgres.

Revision ID: c3d9a5e8f217
Revises: b7e4f1c9a2d8
Create Date: 2026-12-03 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'c3d9a5e8f217'
down_revision: Union[str, None] = 'b7e4f1c9a2d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("cards", sa.Column("plaid_item_id", sa.Integer(), nullable=True))
    op.create_index("ix_cards_plaid_item_id", "cards", ["plaid_item_id"])
    # Cards linked by the 1.6.0 import have only plaid_account_id. Give them
    # their profile's connection when the profile has exactly one.
    # shortcut: a profile with several connections stays NULL (sync skips those
    # cards; disconnecting any of its banks clears them for re-import), upgrade
    # if that turns up in practice.
    op.execute(
        "UPDATE cards SET plaid_item_id = "
        "(SELECT p.id FROM plaid_items p WHERE p.profile_id = cards.profile_id) "
        "WHERE plaid_account_id IS NOT NULL AND plaid_item_id IS NULL "
        "AND (SELECT count(*) FROM plaid_items p WHERE p.profile_id = cards.profile_id) = 1"
    )


def downgrade() -> None:
    op.drop_index("ix_cards_plaid_item_id", table_name="cards")
    op.drop_column("cards", "plaid_item_id")
