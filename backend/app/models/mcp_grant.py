from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow() -> datetime:
    """Naive UTC, so comparisons behave the same on SQLite and Postgres."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class MCPGrant(Base):
    """One connection Claude may use: today a personal token the user created in settings.

    Only the SHA-256 of the token is stored. If an OAuth server is added later,
    its tokens move to their own table (design D2)."""

    __tablename__ = "mcp_grants"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(100))
    scopes: Mapped[str] = mapped_column(String(100))  # space-separated
    profile_ids: Mapped[list[int] | None] = mapped_column(JSON, nullable=True)  # None: every profile
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
