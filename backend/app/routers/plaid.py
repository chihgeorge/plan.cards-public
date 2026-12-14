"""Plaid bank connections: connect a bank, list its credit accounts, import or
link them as cards.

Admin only, and every route 404s while bank sync is off (no Plaid keys, or
open auth mode: design D11). The access token never leaves plaid_service; no
response model here has a field for it.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.card import Card
from app.models.card_benefit import CardBenefit
from app.models.plaid import PlaidCreditRule, PlaidItem, PlaidTransaction
from app.models.profile import Profile
from app.models.user import User
from app.routers.auth import _get_auth_mode, require_admin
from app.schemas.card import CardCreate
from app.schemas.plaid import (
    AssignIn,
    ExchangeIn,
    ImportIn,
    ImportResultRow,
    ItemAccountsOut,
    LinkTokenIn,
    LinkTokenOut,
    PlaidItemOut,
    ReviewBenefit,
    ReviewItemOut,
)
from app.services import plaid_service, plaid_sync
from app.services.card_service import create_card
from app.services.card_vault_crypto import VaultDecryptionError
from app.services.template_loader import get_template
from app.utils.timezone import get_today


logger = logging.getLogger(__name__)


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


def _remove_unsaved(access_token: str) -> None:
    try:
        plaid_service.remove_access_token(access_token)
    except plaid_service.PlaidError as err:
        logger.error("Could not remove an unsaved Plaid item: %s", err.error_code)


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
    item = _owned_item(db, user, data.item_id) if data.item_id is not None else None
    if data.add_accounts and item is None:
        raise HTTPException(status_code=400, detail="add_accounts needs item_id")
    try:
        return LinkTokenOut(link_token=plaid_service.create_link_token(user.id, item, data.add_accounts))
    except plaid_service.PlaidError as err:
        raise _plaid_http_error(db, None, err) from None
    except VaultDecryptionError:
        raise HTTPException(status_code=400, detail="The stored bank connection can't be decrypted. Disconnect and connect it again.") from None


@router.post("/items/{item_id}/reconnected", response_model=PlaidItemOut)
def reconnected(item_id: int, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Link update mode finished: the daily sync may use the bank again."""
    item = _owned_item(db, user, item_id)
    item.status = "ok"
    db.commit()
    return item


@router.post("/exchange", response_model=ItemAccountsOut, status_code=201)
def exchange(data: ExchangeIn, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    _owned_profile(db, user, data.profile_id)
    try:
        access_token, plaid_item_id = plaid_service.exchange_public_token(data.public_token)
    except plaid_service.PlaidError as err:
        raise _plaid_http_error(db, None, err) from None
    # Same item_id = the same Plaid Item another row already holds. Removing
    # it here would cut that connection too, so these two paths only refuse.
    if db.query(PlaidItem).filter(PlaidItem.item_id == plaid_item_id).first():
        raise HTTPException(status_code=409, detail="This bank is already connected")
    item = PlaidItem(
        user_id=user.id,
        profile_id=data.profile_id,
        item_id=plaid_item_id,
        institution_name=data.institution_name,
        history_days=plaid_service.HISTORY_DAYS,
        access_token_enc=b"",  # replaced below, once the row has the id the ciphertext binds to
    )
    try:
        db.add(item)
        db.flush()
        plaid_service.store_access_token(item, access_token)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This bank is already connected") from None
    except Exception:
        # The token was never saved: remove the new Item or Plaid keeps billing it.
        db.rollback()
        _remove_unsaved(access_token)
        raise
    # Saved before /accounts/get: if that fails, the connection stays and
    # GET /items/{id}/accounts retries it without a new Plaid Item.
    return ItemAccountsOut(item=item, accounts=_accounts(db, item))


@router.get("/items", response_model=list[PlaidItemOut])
def list_items(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(PlaidItem).filter(PlaidItem.user_id == user.id).order_by(PlaidItem.id).all()


@router.delete("/items/{item_id}", status_code=204)
def disconnect(item_id: int, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Remove the connection at Plaid, then here. Cards, events and credits
    already applied stay; only the cards' links are cleared."""
    item = _owned_item(db, user, item_id)
    try:
        plaid_service.disconnect_item(db, item)
    except plaid_service.PlaidError as err:
        raise HTTPException(status_code=502, detail=f"Plaid error: {err.error_code}") from None
    db.commit()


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
    pull happens on the daily sync (design D10). A blank open date is estimated
    by that sync, or right here once the connection's history is complete."""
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
        if row.open_date is None and not item.history_days:
            # Connected before estimates: Plaid holds only 90 days, too few to guess from.
            raise HTTPException(status_code=400, detail="Open date is required for this bank connection")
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
            else:
                target = create_card(db, target, user_id=user.id, plaid_account_id=account_id, commit=False)
            target.plaid_item_id = item.id
            db.flush()
            cards.append((account_id, target))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="One of these accounts is already linked") from None
    if item.history_complete_at is not None:
        # The full history is already in, so the daily sync won't estimate these.
        try:
            plaid_sync.estimate_open_dates(item, [card for _, card in cards], get_today(db, item.user_id))
            db.commit()
        except (plaid_service.PlaidError, VaultDecryptionError):
            db.rollback()  # the cards stay; their dates stay blank
    return [ImportResultRow(account_id=account_id, card_id=card.id) for account_id, card in cards]


def _owned_review(db: Session, user: User, review_id: int) -> tuple[PlaidTransaction, Card]:
    row = db.get(PlaidTransaction, review_id)
    item = db.get(PlaidItem, row.plaid_item_id) if row else None
    if not row or not item or item.user_id != user.id or row.kind != "review" or row.reversed_at is not None:
        raise HTTPException(status_code=404, detail="Bank credit not found")
    return row, db.get(Card, row.card_id)


@router.get("/review", response_model=list[ReviewItemOut])
def review_list(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Bank credits no rule or template matched, for the owner to assign."""
    rows = (
        db.query(PlaidTransaction)
        .join(PlaidItem, PlaidItem.id == PlaidTransaction.plaid_item_id)
        .filter(PlaidItem.user_id == user.id, PlaidTransaction.kind == "review",
                PlaidTransaction.reversed_at.is_(None))
        .order_by(PlaidTransaction.posted_date.desc(), PlaidTransaction.id)
        .all()
    )
    out = []
    for row in rows:
        card = db.get(Card, row.card_id)
        out.append(ReviewItemOut(
            id=row.id, card_id=card.id, card_name=card.card_name, name=row.name,
            amount=row.amount, posted_date=row.posted_date,
            benefits=[ReviewBenefit(id=b.id, benefit_name=b.benefit_name)
                      for b in card.benefits if not b.retired and b.benefit_type == "credit"],
        ))
    return out


@router.post("/review/{review_id}/assign", status_code=204)
def review_assign(review_id: int, data: AssignIn, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Apply the credit to a benefit and remember the statement name, so the
    next sync applies the same credit on its own (only lines that say
    "credit" apply on their own; this one stays applied if Plaid modifies it)."""
    row, card = _owned_review(db, user, review_id)
    benefit = db.get(CardBenefit, data.benefit_id)
    if not benefit or benefit.card_id != card.id or benefit.retired:
        raise HTTPException(status_code=404, detail="Benefit not found")
    plaid_sync.apply_credit(row, benefit, card, get_today(db, user.id))
    if row.name and not db.query(PlaidCreditRule).filter(
        PlaidCreditRule.card_id == card.id, PlaidCreditRule.pattern == row.name
    ).first():
        db.add(PlaidCreditRule(card_id=card.id, benefit_id=benefit.id, pattern=row.name))
    db.commit()


@router.post("/review/{review_id}/dismiss", status_code=204)
def review_dismiss(review_id: int, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Not a benefit (a refund, say): drop it from the list."""
    row, _ = _owned_review(db, user, review_id)
    row.kind = "ignored"
    db.commit()
