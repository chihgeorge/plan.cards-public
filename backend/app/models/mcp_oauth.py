from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.mcp_grant import utcnow


class MCPOAuthClient(Base):
    """An OAuth client that registered itself (RFC 7591), e.g. claude.ai.

    Registration is open, so a client proves nothing: the user still approves
    each connection on the consent page."""

    __tablename__ = "mcp_oauth_clients"

    client_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    info: Mapped[dict] = mapped_column(JSON)  # OAuthClientInformationFull, read and written whole
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class MCPOAuthRequest(Base):
    """One /authorize call: waiting on the consent page, then an unused code.

    The id is the handle the consent page uses; the code is stored only as a
    SHA-256 and the row is deleted when the code is exchanged."""

    __tablename__ = "mcp_oauth_requests"
    __table_args__ = (UniqueConstraint("code_hash", name="uq_mcp_oauth_requests_code_hash"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("mcp_oauth_clients.client_id", ondelete="CASCADE"))
    params: Mapped[dict] = mapped_column(JSON)  # AuthorizationParams
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    scopes: Mapped[str | None] = mapped_column(String(100), nullable=True)
    code_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
