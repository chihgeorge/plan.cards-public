"""Plaid bank connections: connect a bank, list its credit accounts, import or
link them as cards.

Admin only, and every route 404s while bank sync is off (no Plaid keys, or
open auth mode: design D11). The access token never leaves plaid_service; no
response model here has a field for it.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.card import Card
from app.models.plaid import PlaidItem
from app.models.profile import Profile
from app.models.user import User
from app.routers.auth import _get_auth_mode, require_admin
from app.schemas.card import CardCreate
from app.schemas.plaid import (
    ExchangeIn,
    ImportIn,
    ImportResultRow,
    ItemAccountsOut,
    LinkTokenIn,
    LinkTokenOut,
    PlaidItemOut,
)
from app.services import plaid_service
from app.services.card_service import create_card
from app.services.card_vault_crypto import VaultDecryptionError
from app.services.template_loader import get_template


def _bank_sync_enabled(db: Session = Depends(get_db)) -> None:
    if not plaid_service.plaid_enabled(_get_auth_mode(db)):
        raise HTTPException(status_code=404, detail="Bank sync is turned off on this server")


router = APIRouter(
    prefix="/api/plaid",
    tags=["plaid"],
    dependencies=[Depends(_bank_sync_enabled), Depends(require_admin)],
)


def _owned_profile(db: Session, user: User, profile_id: int) -> Profile:
    profile = db.get(Profile, profile_id)
    if not profile or profile.user_id != user.id:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile


def _owned_item(db: Session, user: User, item_id: int) -> PlaidItem:
    item = db.get(PlaidItem, item_id)
    if not item or item.user_id != user.id:
        raise HTTPException(status_code=404, detail="Bank connection not found")
    return item


def _plaid_http_error(db: Session, item: PlaidItem | None, err: plaid_service.PlaidError) -> HTTPException:
    if item is not None and err.error_code == "ITEM_LOGIN_REQUIRED":
        item.status = "login_required"
        db.commit()
        return HTTPException(status_code=409, detail="The bank needs you to sign in again")
    return HTTPException(status_code=502, detail=f"Plaid error: {err.error_code}")


def _accounts(db: Session, item: PlaidItem) -> list[dict]:
    try:
        return plaid_service.accounts_with_suggestions(db, item)
    except plaid_service.PlaidError as err:
        raise _plaid_http_error(db, item, err) from None
    except VaultDecryptionError:
        raise HTTPException(
            status_code=400,
            detail="The stored bank connection can't be decrypted (missing encryption key). Reconnect the bank.",
        ) from None


@router.post("/link-token", response_model=LinkTokenOut)
def create_link_token(data: LinkTokenIn, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    _owned_profile(db, user, data.profile_id)
    try:
        return LinkTokenOut(link_token=plaid_service.create_link_token(user.id))
    except plaid_service.PlaidError as err:
        raise _plaid_http_error(db, None, err) from None


@router.post("/exchange", response_model=ItemAccountsOut, status_code=201)
def exchange(data: ExchangeIn, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    _owned_profile(db, user, data.profile_id)
    try:
        access_token, plaid_item_id = plaid_service.exchange_public_token(data.public_token)
    except plaid_service.PlaidError as err:
        raise _plaid_http_error(db, None, err) from None
    if db.query(PlaidItem).filter(PlaidItem.item_id == plaid_item_id).first():
        raise HTTPException(status_code=409, detail="This bank is already connected")
    item = PlaidItem(
        user_id=user.id,
        profile_id=data.profile_id,
        item_id=plaid_item_id,
        institution_name=data.institution_name,
        access_token_enc=b"",  # replaced below, once the row has the id the ciphertext binds to
    )
    db.add(item)
    db.flush()
    plaid_service.store_access_token(item, access_token)
    db.commit()
    # Saved before /accounts/get: if that fails, the connection stays and
    # GET /items/{id}/accounts retries it without a new Plaid Item.
    return ItemAccountsOut(item=item, accounts=_accounts(db, item))


@router.get("/items", response_model=list[PlaidItemOut])
def list_items(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(PlaidItem).filter(PlaidItem.user_id == user.id).order_by(PlaidItem.id).all()


@router.get("/items/{item_id}/accounts", response_model=ItemAccountsOut)
def item_accounts(item_id: int, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Re-open the import screen for an existing connection (design D5)."""
    item = _owned_item(db, user, item_id)
    return ItemAccountsOut(item=item, accounts=_accounts(db, item))


@router.post("/items/{item_id}/import", response_model=list[ImportResultRow])
def import_accounts(
    item_id: int, data: ImportIn, user: User = Depends(require_admin), db: Session = Depends(get_db)
):
    """Create or link a card per account. No transaction sync here: the first
    pull happens on the daily sync (design D10)."""
    item = _owned_item(db, user, item_id)
    # Accounts come from Plaid, not the request, so only this item's credit
    # accounts can be linked.
    accounts = {a["account_id"]: a for a in _accounts(db, item)}

    ids = [row.account_id for row in data.accounts]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=400, detail="Each account can appear only once")

    # Validate every row before writing anything.
    planned: list[tuple[str, Card | CardCreate]] = []
    for row in data.accounts:
        acc = accounts.get(row.account_id)
        if acc is None:
            raise HTTPException(status_code=400, detail=f"Unknown account {row.account_id}")
        if acc["linked_card_id"] is not None:
            raise HTTPException(status_code=409, detail=f"Account {row.account_id} is already linked")
        if row.action == "link":
            card = db.get(Card, row.card_id) if row.card_id else None
            if not card or card.profile_id != item.profile_id or card.deleted_at is not None:
                raise HTTPException(status_code=404, detail="Card not found")
            if card.plaid_account_id is not None:
                raise HTTPException(status_code=409, detail=f"{card.card_name} is already linked")
            planned.append((row.account_id, card))
            continue
        if row.open_date is None:
            raise HTTPException(status_code=400, detail="Open date is required for a new card")
        tmpl = get_template(row.template_id) if row.template_id else None
        if row.template_id and tmpl is None:
            raise HTTPException(status_code=400, detail=f"Unknown template {row.template_id}")
        try:
            planned.append((row.account_id, CardCreate(
                profile_id=item.profile_id,
                template_id=tmpl.id if tmpl else None,
                card_name=(tmpl.name if tmpl else acc["name"])[:200],
                issuer=(tmpl.issuer if tmpl else item.institution_name or "Unknown")[:100],
                network=tmpl.network if tmpl else None,
                # Same rule as the Add Card dialog; 5/24 counts only personal cards.
                card_type="business" if tmpl and "business" in (tmpl.tags or []) else "personal",
                annual_fee=tmpl.annual_fee if tmpl else None,
                last_digits=acc["mask"] if acc["mask"] and acc["mask"].isdigit() and 4 <= len(acc["mask"]) <= 5 else None,
                credit_limit=acc["credit_limit"],
                open_date=row.open_date,
            )))
        except ValidationError as err:
            raise HTTPException(status_code=422, detail=err.errors(include_url=False, include_context=False)) from None

    linked_cards = [card for _, card in planned if isinstance(card, Card)]
    if len(set(c.id for c in linked_cards)) != len(linked_cards):
        raise HTTPException(status_code=400, detail="Each card can be linked to only one account")

    # One transaction: a conflict on any row rolls back every card and link.
    cards = []
    try:
        for account_id, target in planned:
            if isinstance(target, Card):
                target.plaid_account_id = account_id
                db.flush()
                cards.append((account_id, target))
            else:
                cards.append((account_id, create_card(
                    db, target, user_id=user.id, plaid_account_id=account_id, commit=False)))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="One of these accounts is already linked") from None
    return [ImportResultRow(account_id=account_id, card_id=card.id) for account_id, card in cards]
