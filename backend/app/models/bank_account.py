from datetime import date, datetime, timezone

from sqlalchemy import String, Integer, Date, DateTime, ForeignKey, Text, Boolean
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class BankAccount(Base):
    """A bank account and its (at most one) opening bonus."""

    __tablename__ = "bank_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), index=True)
    bank: Mapped[str] = mapped_column(String(100))
    account_name: Mapped[str] = mapped_column(String(200))
    account_type: Mapped[str] = mapped_column(String(20), default="checking")  # checking | savings | brokerage | other
    last_digits: Mapped[str | None] = mapped_column(String(5), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | closed
    open_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    close_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    monthly_fee: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fee_waiver_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Opening bonus
    bonus_amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bonus_requirement: Mapped[str | None] = mapped_column(Text, nullable=True)
    bonus_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    bonus_earned: Mapped[bool] = mapped_column(Boolean, default=False)
    bonus_missed: Mapped[bool] = mapped_column(Boolean, default=False)
    bonus_received_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Closing before this date triggers an early-termination fee or bonus clawback.
    earliest_close_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )
