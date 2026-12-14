"""Personal tokens for the Claude connector: create, list, revoke (settings page)."""
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.mcp_grant import MCPGrant, utcnow
from app.models.profile import Profile
from app.models.user import User
from app.rate_limit import limiter
from app.routers.auth import require_auth
from app.services.mcp_tokens import create_personal_token, mcp_enabled
from app.services.setup_service import get_system_config

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/mcp-auth", tags=["mcp"])


def require_mcp(db: Session = Depends(get_db)) -> None:
    if not mcp_enabled(get_system_config(db, "auth_mode", "open")):
        raise HTTPException(status_code=404, detail="Not Found")


class PersonalTokenIn(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    write: bool = False
    profile_ids: list[int] | None = Field(default=None, min_length=1)


class GrantOut(BaseModel):
    id: int
    label: str
    scopes: list[str]
    profile_ids: list[int] | None
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None


class PersonalTokenOut(GrantOut):
    token: str  # shown once; only its hash is stored


def _out(grant: MCPGrant) -> dict:
    return {
        "id": grant.id, "label": grant.label, "scopes": grant.scopes.split(),
        "profile_ids": grant.profile_ids, "created_at": grant.created_at,
        "expires_at": grant.expires_at, "last_used_at": grant.last_used_at,
    }


@router.post("/personal-tokens", response_model=PersonalTokenOut, status_code=201, dependencies=[Depends(require_mcp)])
@limiter.limit("10/minute")
def create_token(request: Request, data: PersonalTokenIn, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    if data.profile_ids is not None:
        owned = {pid for (pid,) in db.query(Profile.id).filter(Profile.user_id == user.id, Profile.id.in_(data.profile_ids))}
        if owned != set(data.profile_ids):
            raise HTTPException(status_code=400, detail="Unknown profile")
    grant, token = create_personal_token(db, user, data.label.strip() or "Claude", data.write, sorted(set(data.profile_ids)) if data.profile_ids else None)
    return {**_out(grant), "token": token}


@router.get("/grants", response_model=list[GrantOut], dependencies=[Depends(require_mcp)])
def list_grants(user: User = Depends(require_auth), db: Session = Depends(get_db)):
    grants = (
        db.query(MCPGrant)
        .filter(MCPGrant.user_id == user.id, MCPGrant.revoked_at.is_(None))
        .order_by(MCPGrant.created_at.desc())
        .all()
    )
    return [_out(g) for g in grants]


@router.delete("/grants/{grant_id}", status_code=204, dependencies=[Depends(require_mcp)])
def revoke_grant(grant_id: int, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    grant = db.get(MCPGrant, grant_id)
    if grant is None or grant.user_id != user.id or grant.revoked_at is not None:
        raise HTTPException(status_code=404, detail="Not Found")
    grant.revoked_at = utcnow()
    db.commit()
    logger.info("MCP grant %s revoked by user %s", grant.id, user.id)
    return Response(status_code=204)
