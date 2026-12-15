"""Personal tokens for the Claude connector (/api/mcp)."""
import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.config import settings
from app.models.mcp_grant import MCPGrant, utcnow
from app.models.user import User

logger = logging.getLogger(__name__)

TOKEN_PREFIX = "pcmp_"
TOKEN_LIFETIME = timedelta(days=90)
READ_SCOPE = "credits:read"
WRITE_SCOPE = "credits:write"


def mcp_enabled(auth_mode: str) -> bool:
    """Open mode has no credential, so anyone who reaches the URL could mint a token."""
    return settings.mcp_enabled and auth_mode != "open"


def hash_token(token: str) -> str:
    # 256-bit random tokens: a fast hash is enough, no bcrypt needed.
    return hashlib.sha256(token.encode()).hexdigest()


def create_personal_token(
    db: Session, user: User, label: str, write: bool, profile_ids: list[int] | None
) -> tuple[MCPGrant, str]:
    issued = TOKEN_PREFIX + secrets.token_urlsafe(32)
    now = utcnow()
    grant = MCPGrant(
        user_id=user.id,
        label=label,
        scopes=f"{READ_SCOPE} {WRITE_SCOPE}" if write else READ_SCOPE,
        profile_ids=profile_ids,
        token_hash=hash_token(issued),
        created_at=now,
        expires_at=now + TOKEN_LIFETIME,
    )
    db.add(grant)
    db.commit()
    db.refresh(grant)
    logger.info("MCP grant %s created for user %s (%s)", grant.id, user.id, label)
    return grant, issued


def _naive_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def grant_usable(db: Session, grant: MCPGrant | None, now: datetime) -> bool:
    """Not revoked, not past expires_at, and its user may still sign in."""
    if grant is None or grant.revoked_at is not None or _naive_utc(grant.expires_at) <= now:
        return False
    user = db.get(User, grant.user_id)
    if user is None or not user.is_active:
        return False
    # A password change or an auth mode change bumps password_changed_at:
    # tokens made before it stop working, like the session JWT's pwd_ts check.
    if user.password_changed_at and _naive_utc(grant.created_at) < _naive_utc(user.password_changed_at):
        return False
    return True


def verify_token(db: Session, token: str | None) -> MCPGrant | None:
    """The grant a bearer token belongs to, or None. Never raises on bad input."""
    if not token or not token.startswith(TOKEN_PREFIX):
        return None
    grant = db.query(MCPGrant).filter(MCPGrant.token_hash == hash_token(token)).first()
    now = utcnow()
    if not grant_usable(db, grant, now):
        return None
    if grant.access_expires_at is not None and _naive_utc(grant.access_expires_at) <= now:
        return None
    if grant.last_used_at is None or now - _naive_utc(grant.last_used_at) > timedelta(minutes=1):
        grant.last_used_at = now
        db.commit()
    return grant
