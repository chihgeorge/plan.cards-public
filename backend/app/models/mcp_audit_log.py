from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.mcp_grant import utcnow


class MCPAuditLog(Base):
    """One row per record_credit_usage call, refused ones included.

    The daily write cap counts these rows by `local_date` (the user's date)."""

    __tablename__ = "mcp_audit_log"
    __table_args__ = (UniqueConstraint("grant_id", "idempotency_key", name="uq_mcp_audit_log_grant_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    grant_id: Mapped[int | None] = mapped_column(ForeignKey("mcp_grants.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    client_name: Mapped[str] = mapped_column(String(200))  # copied: the log outlives the grant
    tool: Mapped[str] = mapped_column(String(50))
    benefit_id: Mapped[int | None] = mapped_column(ForeignKey("card_benefits.id", ondelete="SET NULL"), nullable=True)
    benefit_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    delta_cents: Mapped[int] = mapped_column(Integer)
    before_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    after_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    outcome: Mapped[str] = mapped_column(String(20))  # "ok" or an error code
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    local_date: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
