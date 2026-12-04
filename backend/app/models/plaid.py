"""Plaid bank sync tables (design: docs Phase 2).

New leaf tables only, so the migration needs no batch rebuild of a parent
table (see card_secret.py). The one column on `cards` is added with a plain
ADD COLUMN plus a unique index.
"""
from datetime import date, datetime, timezone

from sqlalchemy import (
    Date, DateTime, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class PlaidItem(Base):
    """One bank login at Plaid (an Item), covering every account at that bank."""

    __tablename__ = "plaid_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(String(100), unique=True)
    institution_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # encrypt_field(table="plaid_items", column="access_token_enc", pk=id, binding=item_id)
    # with the card vault key (design D2). Never serialized anywhere.
    access_token_enc: Mapped[bytes] = mapped_column(LargeBinary)
    transactions_cursor: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok | login_required
    # days_requested at Link; NULL for Items made before it was recorded (90 days).
    history_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # When Plaid first reported HISTORICAL_UPDATE_COMPLETE; until then every pull is history.
    history_complete_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class PlaidTransaction(Base):
    """Idempotency ledger: each Plaid transaction is applied at most once and can
    be reversed exactly."""

    __tablename__ = "plaid_transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    plaid_item_id: Mapped[int] = mapped_column(ForeignKey("plaid_items.id", ondelete="CASCADE"), index=True)
    transaction_id: Mapped[str] = mapped_column(String(100), unique=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # credit | annual_fee | ignored | review
    name: Mapped[str] = mapped_column(String(200))  # normalized transaction name
    amount: Mapped[int] = mapped_column(Integer)  # absolute transaction amount, cents
    posted_date: Mapped[date] = mapped_column(Date)
    applied_benefit_id: Mapped[int | None] = mapped_column(
        ForeignKey("card_benefits.id", ondelete="SET NULL"), nullable=True
    )
    applied_amount: Mapped[int] = mapped_column(Integer, default=0)  # cents added to amount_used
    # Start of the benefit period the credit was applied to; a reversal subtracts
    # only while that period is still current (design D12).
    applied_period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    # The exact annual_fee_posted event a fee match created (design D6).
    event_id: Mapped[int | None] = mapped_column(
        ForeignKey("card_events.id", ondelete="SET NULL"), nullable=True
    )
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class PlaidCreditRule(Base):
    """Owner rule: a credit with this normalized name on this card counts toward
    this benefit (design D8)."""

    __tablename__ = "plaid_credit_rules"
    __table_args__ = (UniqueConstraint("card_id", "pattern", name="uq_plaid_credit_rules_card_pattern"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"))
    benefit_id: Mapped[int] = mapped_column(ForeignKey("card_benefits.id", ondelete="CASCADE"), index=True)
    pattern: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
