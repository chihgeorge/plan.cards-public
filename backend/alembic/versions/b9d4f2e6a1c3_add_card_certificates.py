"""add card_certificates

Free-night certificates, companion awards and anniversary points, one row
each, for the annual-fee earn-back view. A plain CREATE TABLE, so it runs on
SQLite and Postgres.

Revision ID: b9d4f2e6a1c3
Revises: a8f3c1d6e925
Create Date: 2026-12-08 00:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b9d4f2e6a1c3'
down_revision: Union[str, None] = 'a8f3c1d6e925'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "card_certificates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("card_id", sa.Integer(), sa.ForeignKey("cards.id", ondelete="CASCADE"), nullable=False),
        sa.Column("template_key", sa.String(100), nullable=True),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("issued_on", sa.Date(), nullable=False),
        sa.Column("issued_estimated", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column("value_cents", sa.Integer(), nullable=True),
        sa.Column("value_source", sa.String(200), nullable=True),
        sa.Column("points", sa.Integer(), nullable=True),
        sa.Column("program", sa.String(40), nullable=True),
        sa.Column("redeemed_on", sa.Date(), nullable=True),
        sa.Column("redeemed_value_cents", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("card_id", "template_key", "period_start", name="uq_card_certificates_source"),
    )
    op.create_index("ix_card_certificates_card_id", "card_certificates", ["card_id"])


def downgrade() -> None:
    op.drop_index("ix_card_certificates_card_id", table_name="card_certificates")
    op.drop_table("card_certificates")
