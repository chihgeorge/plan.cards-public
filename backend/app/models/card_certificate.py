"""Free-night certificates, companion awards and anniversary points.

One row per certificate (or points deposit), so each keeps its own issue and
expiry date: an annual cardiversary benefit row resets on the anniversary,
which would drop a certificate that is still valid, and a card can hold
several at once. Rows are created lazily by `value_service` from the card's
template; `template_key` + `period_start` keep that idempotent.
"""
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class CardCertificate(Base):
    __tablename__ = "card_certificates"
    __table_args__ = (
        UniqueConstraint("card_id", "template_key", "period_start", name="uq_card_certificates_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    # NULL for a certificate the owner added by hand.
    template_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # The fee year (anniversary awards) or benefit period (spend awards) it came from.
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    kind: Mapped[str] = mapped_column(String(20))  # free_night | companion | points
    name: Mapped[str] = mapped_column(String(200))
    issued_on: Mapped[date] = mapped_column(Date)
    issued_estimated: Mapped[bool] = mapped_column(Boolean, default=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Published value snapshot in cents; NULL for points and for awards with no published value.
    value_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    value_source: Mapped[str | None] = mapped_column(String(200), nullable=True)
    points: Mapped[int | None] = mapped_column(Integer, nullable=True)
    program: Mapped[str | None] = mapped_column(String(40), nullable=True)
    redeemed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    # The owner's actual cash price; replaces value_cents when set.
    redeemed_value_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

    card: Mapped["Card"] = relationship(back_populates="certificates")  # noqa: F821
