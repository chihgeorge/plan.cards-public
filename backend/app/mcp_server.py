"""Claude connector: an MCP server at /api/mcp, signed in with a personal token.

The routes in main.py call `mcp_endpoint`, which checks the bearer token and
hands the request to the SDK's stateless JSON app. Tools read the caller's
grant from `_grant`. This module must not import the card vault or Plaid:
nothing from them may reach a tool's output.
"""
from collections.abc import Callable, Iterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date
from typing import Annotated

import anyio.to_thread
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.database import get_db
from app.models.card import Card
from app.models.card_benefit import CardBenefit
from app.models.mcp_audit_log import MCPAuditLog
from app.models.profile import Profile
from app.services.benefit_service import UsageRefused, add_usage, list_all_benefits
from app.services.mcp_oauth import public_base, resource_metadata_url
from app.services.mcp_tokens import READ_SCOPE, WRITE_SCOPE, mcp_enabled, verify_token
from app.services.setup_service import get_system_config
from app.utils.period_utils import period_end_for_start
from app.utils.timezone import get_today


@dataclass(frozen=True)
class _Grant:
    grant_id: int
    label: str
    user_id: int
    scopes: frozenset[str]
    profile_ids: frozenset[int] | None
    open_db: Callable[[], Iterator[Session]]


_grant: ContextVar[_Grant] = ContextVar("mcp_grant")

mcp = MCPServer("plan.cards")


class Credit(BaseModel):
    benefit_id: int
    card_id: int
    card_name: str
    issuer: str
    profile_id: int
    profile_name: str
    benefit_name: str
    frequency: str
    amount_cents: int
    used_cents: int
    remaining_cents: int
    period_start: date | None
    period_end: date | None
    days_until_reset: int | None
    # The bank sync may also apply statement credits on this card.
    bank_synced: bool


class UnusedCredits(BaseModel):
    today: date
    credits: list[Credit]


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def list_unused_credits(
    profile_id: Annotated[int | None, Field(description="Only this profile. Omit for every profile this connection may see.")] = None,
    within_days: Annotated[int | None, Field(ge=1, le=400, description="Only credits that reset within this many days.")] = None,
    include_fully_used: bool = False,
) -> UnusedCredits:
    """List the user's statement credits that still have money left in the current period, soonest reset first. Amounts are integer cents."""
    grant = _grant.get()
    if READ_SCOPE not in grant.scopes:
        raise PermissionError("This connection may not read credits.")
    gen = grant.open_db()
    db = next(gen)
    try:
        rows = list_all_benefits(db, profile_id, grant.user_id)
        db.commit()  # keep the period rollovers the listing made
        today = get_today(db, grant.user_id)
        rows = [
            r for r in rows
            if r.benefit_type == "credit"
            and (grant.profile_ids is None or r.profile_id in grant.profile_ids)
            and (include_fully_used or r.amount_used < r.benefit_amount)
            and (within_days is None or (r.days_until_reset is not None and r.days_until_reset <= within_days))
        ]
        card_ids = {r.card_id for r in rows}
        synced = {
            cid for (cid,) in db.query(Card.id).filter(Card.id.in_(card_ids), Card.plaid_account_id.isnot(None))
        } if card_ids else set()
    finally:
        gen.close()
    rows.sort(key=lambda r: (
        r.days_until_reset if r.days_until_reset is not None else 10**6, r.amount_used - r.benefit_amount,
    ))
    return UnusedCredits(today=today, credits=[
        Credit(
            benefit_id=r.id, card_id=r.card_id, card_name=r.card_name, issuer=r.issuer,
            profile_id=r.profile_id, profile_name=r.profile_name, benefit_name=r.benefit_name,
            frequency=r.frequency, amount_cents=r.benefit_amount, used_cents=r.amount_used,
            remaining_cents=max(r.benefit_amount - r.amount_used, 0),
            period_start=r.period_start, period_end=r.period_end, days_until_reset=r.days_until_reset,
            bank_synced=r.card_id in synced,
        )
        for r in rows
    ])


WRITES_PER_DAY = 20
BANK_SYNC_WARNING = (
    "This card's statement credits also come in from the bank sync, "
    "which may add this same credit again when it posts."
)


class RecordedUsage(BaseModel):
    benefit_id: int
    benefit_name: str
    card_name: str
    amount_cents: int
    used_cents: int
    remaining_cents: int
    period_start: date
    period_end: date | None
    audit_id: int
    replayed: bool
    warning: str | None


def _owned_benefit(db: Session, grant: _Grant, benefit_id: int) -> tuple[CardBenefit, Card] | None:
    row = (
        db.query(CardBenefit, Card)
        .join(Card, CardBenefit.card_id == Card.id)
        .join(Profile, Card.profile_id == Profile.id)
        .filter(
            CardBenefit.id == benefit_id, Profile.user_id == grant.user_id,
            Card.deleted_at.is_(None), Card.status == "active", CardBenefit.retired.is_(False),
        )
        .first()
    )
    if row is None or (grant.profile_ids is not None and row[1].profile_id not in grant.profile_ids):
        return None
    return row[0], row[1]


def _result(db: Session, log: MCPAuditLog, benefit: CardBenefit, card: Card, replayed: bool) -> RecordedUsage:
    return RecordedUsage(
        benefit_id=benefit.id, benefit_name=benefit.benefit_name, card_name=card.card_name,
        amount_cents=log.delta_cents, used_cents=log.after_cents,
        remaining_cents=max(benefit.benefit_amount - log.after_cents, 0),
        period_start=log.period_start, period_end=period_end_for_start(benefit.frequency, log.period_start),
        audit_id=log.id, replayed=replayed,
        warning=BANK_SYNC_WARNING if card.plaid_account_id else None,
    )


def _record(db: Session, grant: _Grant, benefit_id: int, delta: int, expected: date | None, key: str | None,
            log: MCPAuditLog) -> RecordedUsage:
    if key is not None:
        done = db.query(MCPAuditLog).filter(MCPAuditLog.grant_id == grant.grant_id, MCPAuditLog.idempotency_key == key).first()
        if done is not None:
            owned = _owned_benefit(db, grant, done.benefit_id) if done.benefit_id else None
            if owned is None:
                raise UsageRefused("not_found", "No such credit.")
            return _result(db, done, *owned, replayed=True)
    writes = db.query(MCPAuditLog).filter(
        MCPAuditLog.grant_id == grant.grant_id, MCPAuditLog.local_date == log.local_date).count()
    if writes >= WRITES_PER_DAY:
        raise UsageRefused("daily_cap", "Write limit for today reached.")
    owned = _owned_benefit(db, grant, benefit_id)
    if owned is None:
        raise UsageRefused("not_found", "No such credit.")
    benefit, card = owned
    log.benefit_id, log.benefit_name = benefit.id, benefit.benefit_name
    if benefit.benefit_type != "credit":
        raise UsageRefused("not_a_credit", "That is a spend threshold, not a credit.")
    before, after, start = add_usage(db, benefit, card, delta, grant.user_id, expected)
    log.before_cents, log.after_cents, log.period_start = before, after, start
    log.outcome, log.idempotency_key = "ok", key
    db.add(log)
    db.commit()
    return _result(db, log, benefit, card, replayed=False)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False))
def record_credit_usage(
    benefit_id: int,
    amount_cents: Annotated[int, Field(ge=-99_999_999, le=99_999_999, description="Cents to add. Negative to correct an earlier entry.")],
    expected_period_start: Annotated[date | None, Field(description="period_start from list_unused_credits. The call is refused if the period has rolled over since.")] = None,
    idempotency_key: Annotated[str | None, Field(max_length=64, description="Same key on a retry, so the amount is added only once.")] = None,
) -> RecordedUsage:
    """Add an amount the user says they used to one credit's current period. Use a negative amount to correct an earlier entry. Only call this after the user states the amount. If more than one credit matches what they said, ask them which one. Pass the period_start you saw in list_unused_credits."""
    grant = _grant.get()
    if WRITE_SCOPE not in grant.scopes:
        raise ToolError("This connection may only read credits. Create a token that can record usage.")
    if amount_cents == 0:
        raise ToolError("amount_cents must not be 0.")
    gen = grant.open_db()
    db = next(gen)
    try:
        def new_log() -> MCPAuditLog:
            return MCPAuditLog(
                grant_id=grant.grant_id, user_id=grant.user_id, client_name=grant.label,
                tool="record_credit_usage", delta_cents=amount_cents, local_date=get_today(db, grant.user_id),
            )
        try:
            try:
                return _record(db, grant, benefit_id, amount_cents, expected_period_start, idempotency_key, new_log())
            except IntegrityError:
                # A rollover race (benefit history) or the same idempotency key
                # committed by a concurrent call: run again on the fresh rows.
                db.rollback()
                return _record(db, grant, benefit_id, amount_cents, expected_period_start, idempotency_key, new_log())
        except UsageRefused as refused:
            db.rollback()
            # A second transaction: the refused attempt is logged and counts toward the cap.
            log = new_log()
            if refused.code != "not_found":
                owned = _owned_benefit(db, grant, benefit_id)
                if owned:
                    log.benefit_id, log.benefit_name = owned[0].id, owned[0].benefit_name
            log.outcome = refused.code
            db.add(log)
            db.commit()
            raise ToolError(str(refused)) from None
    finally:
        gen.close()


# Set by mcp_lifespan; None while the app is not running.
_inner: list[ASGIApp | None] = [None]


@asynccontextmanager
async def mcp_lifespan():
    """Build a fresh SDK app and run its session manager (each one runs only once)."""
    inner = mcp.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        # Every request carries a bearer token, so DNS rebinding gains nothing,
        # and behind the Vercel rewrite the Host is the backend's own.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    async with mcp.session_manager.run():
        _inner[0] = inner
        try:
            yield
        finally:
            _inner[0] = None


def _check(open_db: Callable[[], Iterator[Session]], token: str | None, base: str) -> JSONResponse | _Grant:
    gen = open_db()
    db = next(gen)
    try:
        if not mcp_enabled(get_system_config(db, "auth_mode", "open")):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        grant = verify_token(db, token)
        if grant is None:
            # resource_metadata points OAuth clients (claude.ai) at the discovery document.
            challenge = f'Bearer error="invalid_token", resource_metadata="{resource_metadata_url(base)}"'
            return JSONResponse({"detail": "Not authenticated"}, status_code=401, headers={"WWW-Authenticate": challenge})
        return _Grant(
            grant_id=grant.id,
            label=grant.label,
            user_id=grant.user_id,
            scopes=frozenset(grant.scopes.split()),
            profile_ids=None if grant.profile_ids is None else frozenset(grant.profile_ids),
            open_db=open_db,
        )
    finally:
        gen.close()


async def _serve(scope: Scope, receive: Receive, send: Send) -> None:
    # scope["app"] is the FastAPI app; tests override get_db on it.
    open_db = scope["app"].dependency_overrides.get(get_db, get_db)
    headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope.get("headers") or []}
    auth = headers.get("authorization", "")
    token = auth[7:].strip() if auth[:7].lower() == "bearer " else None
    # Sync DB work (and a last_used_at commit): keep it off the event loop.
    result = await anyio.to_thread.run_sync(_check, open_db, token, public_base(headers))
    if isinstance(result, JSONResponse):
        await result(scope, receive, send)
        return
    inner = _inner[0]
    if inner is None:
        await JSONResponse({"detail": "MCP is not running"}, status_code=503)(scope, receive, send)
        return
    _grant.set(result)
    # Served at /api/mcp and /api/mcp/; the SDK app answers at its own root.
    await inner(dict(scope, path="/", raw_path=b"/", root_path=""), receive, send)


class _Endpoint:
    """A class, so Starlette's Route passes it the raw ASGI call, not a Request."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await _serve(scope, receive, send)


mcp_endpoint = _Endpoint()
