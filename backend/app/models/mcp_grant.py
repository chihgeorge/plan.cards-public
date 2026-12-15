from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow() -> datetime:
    """Naive UTC, so comparisons behave the same on SQLite and Postgres."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class MCPGrant(Base):
    """One connection Claude may use: a personal token the user created in
    settings, or an OAuth connection (client_id set) approved on the consent page.

    Only SHA-256 hashes of tokens are stored. For OAuth, token_hash is the
    current access token, which expires at access_expires_at; expires_at is the
    refresh token's expiry and moves forward with each refresh."""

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
    client_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    refresh_hash: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    access_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
