"""OAuth for the Claude connector, so claude.ai can connect without a pasted token.

The MCP SDK's handlers do the protocol work (PKCE, redirect URI and code
checks, client authentication); this module stores their state in the
database. Flow: claude.ai registers itself (/register), sends the browser to
/authorize, which redirects to the consent page (/connect?request=...); the
signed-in user approves there, which issues a one-time code; /token swaps the
code for an access token (1 hour) and a refresh token (90 days, rotated on
each use). Each approved connection is one MCPGrant row, so the settings list,
revoke, the audit log and the daily write cap work as for personal tokens.
"""
import secrets
from collections.abc import Callable, Iterator, Mapping
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import anyio
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthMetadata, OAuthToken, ProtectedResourceMetadata
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.config import settings
from app.models.mcp_grant import MCPGrant, utcnow
from app.models.mcp_oauth import MCPOAuthClient, MCPOAuthRequest
from app.services.mcp_tokens import (
    READ_SCOPE,
    TOKEN_LIFETIME,
    TOKEN_PREFIX,
    WRITE_SCOPE,
    grant_usable,
    hash_token,
)

REFRESH_PREFIX = "pcmr_"
ACCESS_LIFETIME = timedelta(hours=1)
REQUEST_LIFETIME = timedelta(minutes=10)  # time to sign in and approve
CODE_LIFETIME = timedelta(minutes=5)
REGISTRATIONS_PER_HOUR = 50  # registration is open: cap how fast it can fill the table
SCOPES = [READ_SCOPE, WRITE_SCOPE]
OAUTH_PREFIX = "/api/mcp-oauth"
MCP_PATH = "/api/mcp"

OpenDb = Callable[[], Callable[[], Iterator[Session]]]


def public_base(headers: Mapping[str, str]) -> str:
    """The site's public origin: PUBLIC_URL, else the forwarded or direct Host."""
    if settings.public_url:
        return settings.public_url.rstrip("/")
    proto = headers.get("x-forwarded-proto", "").split(",")[0].strip() or "http"
    host = headers.get("x-forwarded-host", "").split(",")[0].strip() or headers.get("host", "")
    return f"{proto}://{host}"


def resource_metadata_url(base: str) -> str:
    return f"{base}/.well-known/oauth-protected-resource{MCP_PATH}"


def protected_resource_metadata(base: str) -> ProtectedResourceMetadata:
    return ProtectedResourceMetadata(
        resource=f"{base}{MCP_PATH}", authorization_servers=[base], scopes_supported=SCOPES,
        resource_name="plan.cards",
    )


def authorization_server_metadata(base: str) -> OAuthMetadata:
    return OAuthMetadata(
        issuer=base,
        authorization_endpoint=f"{base}{OAUTH_PREFIX}/authorize",
        token_endpoint=f"{base}{OAUTH_PREFIX}/token",
        registration_endpoint=f"{base}{OAUTH_PREFIX}/register",
        revocation_endpoint=f"{base}{OAUTH_PREFIX}/revoke",
        scopes_supported=SCOPES,
        response_types_supported=["code"],
        grant_types_supported=["authorization_code", "refresh_token"],
        token_endpoint_auth_methods_supported=["none", "client_secret_post", "client_secret_basic"],
        revocation_endpoint_auth_methods_supported=["client_secret_post", "client_secret_basic"],
        code_challenge_methods_supported=["S256"],
    )


def _ts(dt: datetime) -> int:
    return int(dt.replace(tzinfo=timezone.utc).timestamp())


def _issue(scopes: str, now: datetime) -> tuple[OAuthToken, dict]:
    """New access and refresh tokens, and the grant columns that store them."""
    access = TOKEN_PREFIX + secrets.token_urlsafe(32)
    refresh = REFRESH_PREFIX + secrets.token_urlsafe(32)
    values = {
        "token_hash": hash_token(access), "refresh_hash": hash_token(refresh), "scopes": scopes,
        "access_expires_at": now + ACCESS_LIFETIME, "expires_at": now + TOKEN_LIFETIME,
    }
    token = OAuthToken(
        access_token=access, expires_in=int(ACCESS_LIFETIME.total_seconds()), refresh_token=refresh, scope=scopes,
    )
    return token, values


# --- consent page (called from the FastAPI router, sync) ---

def pending_request(db: Session, request_id: str) -> tuple[MCPOAuthRequest, OAuthClientInformationFull] | None:
    """A request still waiting for the user's answer."""
    row = db.get(MCPOAuthRequest, request_id)
    if row is None or row.user_id is not None or row.expires_at <= utcnow():
        return None
    client = db.get(MCPOAuthClient, row.client_id)
    if client is None:
        return None
    return row, OAuthClientInformationFull.model_validate(client.info)


def decide(db: Session, row: MCPOAuthRequest, user_id: int, approve: bool, write: bool) -> str:
    """Record the user's answer; returns the URL to send the browser back to the client."""
    params = AuthorizationParams.model_validate(row.params)
    if not approve:
        db.delete(row)
        db.commit()
        return construct_redirect_uri(str(params.redirect_uri), error="access_denied", state=params.state)
    code = secrets.token_urlsafe(32)
    row.user_id = user_id
    row.scopes = f"{READ_SCOPE} {WRITE_SCOPE}" if write else READ_SCOPE
    row.code_hash = hash_token(code)
    row.expires_at = utcnow() + CODE_LIFETIME
    db.commit()
    return construct_redirect_uri(str(params.redirect_uri), code=code, state=params.state)


def client_label(client: OAuthClientInformationFull) -> str:
    return (client.client_name or "OAuth app").strip()[:100] or "OAuth app"


def redirect_host(row: MCPOAuthRequest) -> str:
    return urlparse(str(row.params.get("redirect_uri", ""))).netloc


# --- the SDK provider (async; each call runs its DB work in a thread) ---

class DBProvider:
    def __init__(self, open_db: OpenDb):
        self._open_db = open_db

    async def _run(self, fn: Callable[[Session], object]):
        def work():
            gen = self._open_db()()
            db = next(gen)
            try:
                return fn(db)
            finally:
                gen.close()
        return await anyio.to_thread.run_sync(work)

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        def fn(db: Session):
            row = db.get(MCPOAuthClient, client_id)
            return None if row is None else OAuthClientInformationFull.model_validate(row.info)
        return await self._run(fn)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        def fn(db: Session):
            since = utcnow() - timedelta(hours=1)
            if db.query(MCPOAuthClient).filter(MCPOAuthClient.created_at >= since).count() >= REGISTRATIONS_PER_HOUR:
                raise RegistrationError(error="invalid_client_metadata", error_description="Too many registrations; try again later.")
            # shortcut: clients that never connect are kept forever; prune old unused ones if the table grows.
            db.add(MCPOAuthClient(client_id=client_info.client_id, info=client_info.model_dump(mode="json")))
            db.commit()
        await self._run(fn)

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        def fn(db: Session):
            now = utcnow()
            db.query(MCPOAuthRequest).filter(MCPOAuthRequest.expires_at <= now).delete()
            request_id = secrets.token_urlsafe(32)
            db.add(MCPOAuthRequest(
                id=request_id, client_id=client.client_id, params=params.model_dump(mode="json"),
                expires_at=now + REQUEST_LIFETIME,
            ))
            db.commit()
            return request_id
        request_id = await self._run(fn)
        # Relative without PUBLIC_URL: the browser resolves it against the site it called /authorize on.
        return f"{settings.public_url.rstrip('/')}/connect?request={request_id}"

    async def load_authorization_code(self, client: OAuthClientInformationFull, authorization_code: str) -> AuthorizationCode | None:
        def fn(db: Session):
            row = db.query(MCPOAuthRequest).filter(MCPOAuthRequest.code_hash == hash_token(authorization_code)).first()
            if row is None or row.client_id != client.client_id or row.user_id is None:
                return None
            params = AuthorizationParams.model_validate(row.params)
            return AuthorizationCode(
                code=authorization_code, scopes=row.scopes.split(), expires_at=_ts(row.expires_at),
                client_id=row.client_id, code_challenge=params.code_challenge, redirect_uri=params.redirect_uri,
                redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
                resource=params.resource, subject=str(row.user_id),
            )
        return await self._run(fn)

    async def exchange_authorization_code(self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode) -> OAuthToken:
        def fn(db: Session):
            row = db.query(MCPOAuthRequest).filter(MCPOAuthRequest.code_hash == hash_token(authorization_code.code)).first()
            if row is None:
                raise TokenError(error="invalid_grant", error_description="Authorization code already used.")
            # One use: of two concurrent exchanges, only one deletes the row.
            if db.query(MCPOAuthRequest).filter(MCPOAuthRequest.id == row.id).delete() != 1:
                db.rollback()
                raise TokenError(error="invalid_grant", error_description="Authorization code already used.")
            now = utcnow()
            token, values = _issue(row.scopes, now)
            db.add(MCPGrant(
                user_id=row.user_id, label=client_label(client), profile_ids=None,
                client_id=client.client_id, created_at=now, **values,
            ))
            db.commit()
            return token
        return await self._run(fn)

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> RefreshToken | None:
        def fn(db: Session):
            if not refresh_token.startswith(REFRESH_PREFIX):
                return None
            grant = db.query(MCPGrant).filter(MCPGrant.refresh_hash == hash_token(refresh_token)).first()
            if grant is None or grant.client_id != client.client_id or not grant_usable(db, grant, utcnow()):
                return None
            return RefreshToken(
                token=refresh_token, client_id=grant.client_id, scopes=grant.scopes.split(),
                expires_at=_ts(grant.expires_at), subject=str(grant.user_id),
            )
        return await self._run(fn)

    async def exchange_refresh_token(self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]) -> OAuthToken:
        def fn(db: Session):
            old_hash = hash_token(refresh_token.token)
            grant = db.query(MCPGrant).filter(MCPGrant.refresh_hash == old_hash).first()
            if grant is None:
                raise TokenError(error="invalid_grant", error_description="Refresh token already used.")
            new_scopes = " ".join(s for s in SCOPES if s in scopes) or READ_SCOPE
            token, values = _issue(new_scopes, utcnow())
            # Rotate only if no concurrent refresh got there first.
            done = db.execute(
                update(MCPGrant).where(MCPGrant.id == grant.id, MCPGrant.refresh_hash == old_hash)
                .values(**values).execution_options(synchronize_session=False)
            ).rowcount
            if done != 1:
                db.rollback()
                raise TokenError(error="invalid_grant", error_description="Refresh token already used.")
            db.commit()
            return token
        return await self._run(fn)

    async def load_access_token(self, token: str) -> AccessToken | None:
        def fn(db: Session):
            grant = db.query(MCPGrant).filter(MCPGrant.token_hash == hash_token(token)).first()
            now = utcnow()
            if grant is None or grant.client_id is None or not grant_usable(db, grant, now):
                return None
            if grant.access_expires_at is not None and grant.access_expires_at <= now:
                return None
            return AccessToken(
                token=token, client_id=grant.client_id, scopes=grant.scopes.split(),
                expires_at=_ts(grant.access_expires_at) if grant.access_expires_at else None,
                subject=str(grant.user_id),
            )
        return await self._run(fn)

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        def fn(db: Session):
            h = hash_token(token.token)
            grant = db.query(MCPGrant).filter((MCPGrant.token_hash == h) | (MCPGrant.refresh_hash == h)).first()
            if grant is not None and grant.revoked_at is None:
                grant.revoked_at = utcnow()
                db.commit()
        await self._run(fn)
