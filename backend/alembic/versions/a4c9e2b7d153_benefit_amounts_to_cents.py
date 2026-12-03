"""store card_benefits amounts in cents

benefit_amount and amount_used held whole dollars, so a $7.50 credit could not
be recorded. Both columns keep their Integer type and now hold cents. Plain
UPDATEs, so this runs unchanged on SQLite and Postgres.

Revision ID: a4c9e2b7d153
Revises: d1a7c3e9f042
Create Date: 2026-12-02 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'a4c9e2b7d153'
down_revision: Union[str, None] = 'd1a7c3e9f042'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Old API cap was $99,999,999; x100 of that overflows a 32-bit Postgres Integer.
# Clamp legacy values to the new cap ($999,999) first; anything above was a typo.
_CAP_DOLLARS = 999_999


def upgrade() -> None:
    op.execute(
        "UPDATE card_benefits SET "
        f"benefit_amount = CASE WHEN benefit_amount > {_CAP_DOLLARS} THEN {_CAP_DOLLARS} ELSE benefit_amount END * 100, "
        f"amount_used = CASE WHEN amount_used > {_CAP_DOLLARS} THEN {_CAP_DOLLARS} ELSE amount_used END * 100"
    )


def downgrade() -> None:
    # Integer division drops sub-dollar cents, which dollars cannot represent.
    op.execute(
        "UPDATE card_benefits SET benefit_amount = benefit_amount / 100, "
        "amount_used = amount_used / 100"
    )
