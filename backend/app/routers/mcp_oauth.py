"""OAuth endpoints for the Claude connector: discovery, the SDK's protocol
handlers, and the consent page's API. All of them 404 while the connector is off."""
import anyio
from fastapi import APIRouter, Depends, HTTPException
from mcp.server.auth.handlers.authorize import AuthorizationHandler
from mcp.server.auth.handlers.register import RegistrationHandler
from mcp.server.auth.handlers.revoke import RevocationHandler
from mcp.server.auth.handlers.token import TokenHandler
from mcp.server.auth.middleware.client_auth import ClientAuthenticator
from mcp.server.auth.routes import _body_limited, _cors, cors_middleware
from mcp.server.auth.settings import ClientRegistrationOptions
from pydantic import BaseModel
from sqlalchemy.orm import Session
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route, request_response
from starlette.types import ASGIApp, Receive, Scope, Send

from app.database import get_db
from app.models.user import User
from app.routers.auth import require_auth
from app.routers.mcp_auth import require_mcp
from app.services.mcp_oauth import (
    MCP_PATH,
    OAUTH_PREFIX,
    SCOPES,
    WRITE_SCOPE,
    DBProvider,
    OpenDb,
    authorization_server_metadata,
    client_label,
    decide,
    pending_request,
    protected_resource_metadata,
    public_base,
    redirect_host,
)
from app.services.mcp_tokens import mcp_enabled
from app.services.setup_service import get_system_config

# --- consent page API (FastAPI, signed-in user) ---

router = APIRouter(prefix="/api/mcp-auth/oauth-requests", tags=["mcp"], dependencies=[Depends(require_mcp)])


class ConsentOut(BaseModel):
    client_name: str
    redirect_host: str
    write_requested: bool


class ConsentIn(BaseModel):
    approve: bool
    write: bool = False


class ConsentResult(BaseModel):
    redirect_url: str


def _pending(db: Session, request_id: str):
    found = pending_request(db, request_id)
    if found is None:
        raise HTTPException(status_code=404, detail="This connection request has expired. Start again from Claude.")
    return found


@router.get("/{request_id}", response_model=ConsentOut)
def get_request(request_id: str, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    row, client = _pending(db, request_id)
    return {
        "client_name": client_label(client),
        "redirect_host": redirect_host(row),
        "write_requested": WRITE_SCOPE in (row.params.get("scopes") or []),
    }


@router.post("/{request_id}", response_model=ConsentResult)
def answer_request(request_id: str, body: ConsentIn, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    row, _ = _pending(db, request_id)
    return {"redirect_url": decide(db, row, user.id, body.approve, body.write)}


# --- discovery and protocol endpoints (plain Starlette routes) ---

class _Gate:
    """404 unless the connector is on, like require_mcp for FastAPI routes."""

    def __init__(self, inner: ASGIApp):
        self.inner = inner

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        open_db = scope["app"].dependency_overrides.get(get_db, get_db)

        def on() -> bool:
            gen = open_db()
            db = next(gen)
            try:
                return mcp_enabled(get_system_config(db, "auth_mode", "open"))
            finally:
                gen.close()

        if not await anyio.to_thread.run_sync(on):
            await JSONResponse({"detail": "Not Found"}, status_code=404)(scope, receive, send)
            return
        await self.inner(scope, receive, send)


async def _resource_metadata(request: Request) -> JSONResponse:
    meta = protected_resource_metadata(public_base(request.headers))
    return JSONResponse(meta.model_dump(mode="json", exclude_none=True))


async def _server_metadata(request: Request) -> JSONResponse:
    meta = authorization_server_metadata(public_base(request.headers))
    return JSONResponse(meta.model_dump(mode="json", exclude_none=True))


def oauth_routes(open_db: OpenDb) -> list[Route]:
    provider = DBProvider(open_db)
    authenticator = ClientAuthenticator(provider)
    registration = RegistrationHandler(provider, options=ClientRegistrationOptions(enabled=True, default_scopes=SCOPES))
    get_only = ["GET", "OPTIONS"]
    post_only = ["POST", "OPTIONS"]

    def route(path: str, app: ASGIApp, methods: list[str]) -> Route:
        return Route(path, _Gate(app), methods=methods)

    return [
        route("/.well-known/oauth-protected-resource", cors_middleware(_resource_metadata, get_only), get_only),
        route(f"/.well-known/oauth-protected-resource{MCP_PATH}", cors_middleware(_resource_metadata, get_only), get_only),
        route("/.well-known/oauth-authorization-server", cors_middleware(_server_metadata, get_only), get_only),
        # No CORS on /authorize: the browser is sent there, not a script.
        route(f"{OAUTH_PREFIX}/authorize", _body_limited(request_response(AuthorizationHandler(provider).handle)), ["GET", "POST"]),
        route(f"{OAUTH_PREFIX}/token", _cors(_body_limited(request_response(TokenHandler(provider, authenticator).handle)), post_only), post_only),
        route(f"{OAUTH_PREFIX}/register", _cors(_body_limited(request_response(registration.handle)), post_only), post_only),
        route(f"{OAUTH_PREFIX}/revoke", _cors(_body_limited(request_response(RevocationHandler(provider, authenticator).handle)), post_only), post_only),
    ]
