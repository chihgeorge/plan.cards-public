"""add Plaid bank sync tables

plaid_items, plaid_transactions and plaid_credit_rules are new leaf tables.
cards.plaid_account_id is added with a plain ADD COLUMN and a unique index
instead of a batch rebuild: rebuilding `cards` on SQLite would cascade-delete
its child rows (see b62f8a03d1e5). Both statements run unchanged on Postgres.

Revision ID: b7e4f1c9a2d8
Revises: a4c9e2b7d153
Create Date: 2026-12-03 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b7e4f1c9a2d8'
down_revision: Union[str, None] = 'a4c9e2b7d153'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "plaid_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("profile_id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.String(length=100), nullable=False),
        sa.Column("institution_name", sa.String(length=200), nullable=True),
        sa.Column("access_token_enc", sa.LargeBinary(), nullable=False),
        sa.Column("transactions_cursor", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["profile_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("item_id"),
    )
    op.create_index("ix_plaid_items_user_id", "plaid_items", ["user_id"])
    op.create_index("ix_plaid_items_profile_id", "plaid_items", ["profile_id"])

    op.create_table(
        "plaid_transactions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("plaid_item_id", sa.Integer(), nullable=False),
        sa.Column("transaction_id", sa.String(length=100), nullable=False),
        sa.Column("card_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("posted_date", sa.Date(), nullable=False),
        sa.Column("applied_benefit_id", sa.Integer(), nullable=True),
        sa.Column("applied_amount", sa.Integer(), nullable=False),
        sa.Column("applied_period_start", sa.Date(), nullable=True),
        sa.Column("event_id", sa.Integer(), nullable=True),
        sa.Column("reversed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["plaid_item_id"], ["plaid_items.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["card_id"], ["cards.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["applied_benefit_id"], ["card_benefits.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["event_id"], ["card_events.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("transaction_id"),
    )
    op.create_index("ix_plaid_transactions_plaid_item_id", "plaid_transactions", ["plaid_item_id"])
    op.create_index("ix_plaid_transactions_card_id", "plaid_transactions", ["card_id"])

    op.create_table(
        "plaid_credit_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("card_id", sa.Integer(), nullable=False),
        sa.Column("benefit_id", sa.Integer(), nullable=False),
        sa.Column("pattern", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["card_id"], ["cards.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["benefit_id"], ["card_benefits.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("card_id", "pattern", name="uq_plaid_credit_rules_card_pattern"),
    )
    op.create_index("ix_plaid_credit_rules_benefit_id", "plaid_credit_rules", ["benefit_id"])

    op.add_column("cards", sa.Column("plaid_account_id", sa.String(length=100), nullable=True))
    op.create_index("ix_cards_plaid_account_id", "cards", ["plaid_account_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_cards_plaid_account_id", table_name="cards")
    # DROP COLUMN is native on SQLite >= 3.35 and on Postgres; no batch rebuild.
    op.drop_column("cards", "plaid_account_id")
    op.drop_index("ix_plaid_credit_rules_benefit_id", table_name="plaid_credit_rules")
    op.drop_table("plaid_credit_rules")
    op.drop_index("ix_plaid_transactions_card_id", table_name="plaid_transactions")
    op.drop_index("ix_plaid_transactions_plaid_item_id", table_name="plaid_transactions")
    op.drop_table("plaid_transactions")
    op.drop_index("ix_plaid_items_profile_id", table_name="plaid_items")
    op.drop_index("ix_plaid_items_user_id", table_name="plaid_items")
    op.drop_table("plaid_items")
