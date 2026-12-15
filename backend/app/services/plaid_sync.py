"""Daily bank sync: turn Plaid transactions on linked cards into annual fee
events and benefit usage, with the plaid_transactions ledger making every
change idempotent and exactly reversible.

Plaid amounts: positive = money out (a charge), negative = money in (a
credit or payment). Only posted transactions count; pending ones are skipped
and come back as new transactions once they post.
"""
import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy.orm import Session, object_session

from app.models.card import Card
from app.models.card_benefit import CardBenefit
from app.models.card_event import CardEvent
from app.models.plaid import PlaidCreditRule, PlaidItem, PlaidTransaction
from app.services import plaid_service
from app.services.benefit_service import _refresh_period
from app.services.card_service import _maybe_anchor_af_date, _recalculate_af_date_after_delete
from app.services.card_vault_crypto import VaultDecryptionError
from app.services.template_loader import get_template
from app.utils.period_utils import period_end_for_start
from app.utils.timezone import get_today

logger = logging.getLogger(__name__)

FEE_WORDS = ("annual fee", "membership fee")
FEE_TOLERANCE_CENTS = 100
FEE_MATCH_DAYS = 30
PAYMENT_CATEGORIES = {"LOAN_PAYMENTS", "TRANSFER_IN"}
PAYMENT_WORDS = ("payment", "autopay")
# A first pull can reach 24 months back; older credits are long settled, so
# they are recorded as ignored instead of filling the review list.
REVIEW_HISTORY_DAYS = 90
ESTIMATE_EDGE_DAYS = 30  # a first transaction this close to the history's start is not an open date


def normalize_name(text: str) -> str:
    """Lowercase words without digits: drops the reference codes banks append
    ("GRUBHUB 8XK2"), so one merchant's credits share a rule pattern."""
    words = "".join(ch if ch.isalnum() else " " for ch in text.lower()).split()
    return " ".join(w for w in words if not any(ch.isdigit() for ch in w))[:200]


def _cents(amount) -> int:
    return int((abs(Decimal(str(amount))) * 100).quantize(Decimal("1")))


def _is_payment(txn: dict, name: str) -> bool:
    primary = (txn.get("personal_finance_category") or {}).get("primary")
    if primary:
        return primary in PAYMENT_CATEGORIES
    return any(w in name for w in PAYMENT_WORDS)


def _is_fee(card: Card, name: str, cents: int) -> bool:
    return (
        any(w in name for w in FEE_WORDS)
        and bool(card.annual_fee)
        and abs(cents - card.annual_fee * 100) <= FEE_TOLERANCE_CENTS
    )


def _match_benefit(db: Session, card: Card, name: str) -> CardBenefit | None:
    """Owner rules first, then the card template's transaction_patterns."""
    for rule in db.query(PlaidCreditRule).filter(PlaidCreditRule.card_id == card.id).all():
        if rule.pattern and rule.pattern in name:
            benefit = db.get(CardBenefit, rule.benefit_id)
            if benefit is not None and not benefit.retired:
                return benefit
    tmpl = get_template(card.template_id) if card.template_id else None
    if tmpl is None or tmpl.benefits is None:
        return None
    benefits = [b for b in card.benefits if not b.retired]
    for credit in tmpl.benefits.credits:
        patterns = [normalize_name(p) for p in credit.transaction_patterns]
        if not any(p and p in name for p in patterns):
            continue
        for b in benefits:
            if (credit.key and b.template_key == credit.key) or b.benefit_name == credit.name:
                return b
    return None


def apply_credit(row: PlaidTransaction, benefit: CardBenefit, card: Card, today: date) -> None:
    """Add the credit to the benefit if it posted in the current period,
    capped at what is left. Records what was applied, for exact reversal."""
    row.kind = "credit"
    row.applied_benefit_id = benefit.id
    # Read amount_used fresh and lock the row (Postgres), so a connector write
    # committed since this benefit was loaded is not overwritten below.
    db = object_session(benefit)
    db.flush()
    db.refresh(benefit, with_for_update=True)
    _refresh_period(benefit, card.open_date, today)
    start = benefit.period_start
    if benefit.retired or start is None or not (start <= row.posted_date <= period_end_for_start(benefit.frequency, start)):
        row.applied_amount = 0
        return
    applied = max(0, min(row.amount, benefit.benefit_amount - benefit.amount_used))
    benefit.amount_used += applied
    row.applied_amount = applied
    row.applied_period_start = start


def _apply_fee(db: Session, row: PlaidTransaction, card: Card, user_id: int) -> None:
    """Design D6: an exact fee event near the date wins; an approximate one
    (backfilled by create_card) is replaced by this real one."""
    row.kind = "annual_fee"
    near = (
        db.query(CardEvent)
        .filter(
            CardEvent.card_id == card.id,
            CardEvent.event_type == "annual_fee_posted",
            CardEvent.event_date >= row.posted_date - timedelta(days=FEE_MATCH_DAYS),
            CardEvent.event_date <= row.posted_date + timedelta(days=FEE_MATCH_DAYS),
        )
        .all()
    )
    if any(not (e.metadata_json or {}).get("approximate_date") for e in near):
        return
    for e in near:
        db.delete(e)
    event = CardEvent(
        card_id=card.id,
        event_type="annual_fee_posted",
        event_date=row.posted_date,
        description="Annual fee from bank sync",
        metadata_json={"annual_fee": round(row.amount / 100)},
    )
    db.add(event)
    db.flush()
    row.event_id = event.id
    _maybe_anchor_af_date(db, event, user_id)


def reverse(db: Session, row: PlaidTransaction, card: Card | None, user_id: int, today: date) -> None:
    """Undo exactly what the row applied (design D12, D13)."""
    if row.reversed_at is not None:
        return
    if row.kind == "annual_fee" and row.event_id:
        event = db.get(CardEvent, row.event_id)
        if event is not None:
            db.delete(event)
            db.flush()
            if card is not None:
                _recalculate_af_date_after_delete(db, card, user_id)
    elif row.kind == "credit" and row.applied_amount and row.applied_benefit_id:
        benefit = db.get(CardBenefit, row.applied_benefit_id)
        if benefit is not None and card is not None:
            _refresh_period(benefit, card.open_date, today)
            # A credit from a period that already rolled over comes out of that
            # period's history; the new period's usage is not its to take back.
            if benefit.period_start == row.applied_period_start:
                benefit.amount_used = max(0, benefit.amount_used - row.applied_amount)
            else:
                for past in benefit.usage_periods:
                    if past.period_start == row.applied_period_start:
                        past.amount_used = max(0, past.amount_used - row.applied_amount)
    row.reversed_at = datetime.now(timezone.utc).replace(tzinfo=None)


def _restore_history(db: Session, row: PlaidTransaction, benefit_id: int, start: date | None) -> None:
    """A modified credit from a period that already rolled over goes back into
    the history row reverse() took it out of, at its new amount, while its date
    is still inside that period."""
    if row.applied_benefit_id != benefit_id:  # the credit now matches another benefit
        return
    benefit = db.get(CardBenefit, benefit_id)
    for past in benefit.usage_periods:
        if past.period_start == start and start <= row.posted_date <= period_end_for_start(benefit.frequency, start):
            row.applied_amount = max(0, min(row.amount, benefit.benefit_amount - past.amount_used))
            past.amount_used += row.applied_amount
            row.applied_period_start = start


def _add(db: Session, item: PlaidItem, card: Card, txn: dict, today: date, auto: bool = True) -> PlaidTransaction | None:
    # The raw statement line keeps "annual fee" and "credit"; Plaid's
    # merchant_name would turn a fee into "american express" and a refund
    # and a statement credit into the same "uber".
    name = normalize_name(txn.get("name") or txn.get("merchant_name") or "")
    cents = _cents(txn["amount"])
    positive = Decimal(str(txn["amount"])) > 0
    row = PlaidTransaction(
        plaid_item_id=item.id,
        transaction_id=txn["transaction_id"],
        card_id=card.id,
        name=name,
        amount=cents,
        posted_date=date.fromisoformat(txn["date"]),
        applied_amount=0,
    )
    if positive:
        if not _is_fee(card, name, cents):
            return None  # ordinary purchases are not recorded
        db.add(row)
        _apply_fee(db, row, card, item.user_id)
        return row
    if cents == 0 or _is_payment(txn, name):
        return None  # card payments never reach the review list (D3, D15)
    db.add(row)
    # Only a statement credit applies on its own; a plain merchant refund that
    # happens to match a rule still goes to the owner. On a connection's first
    # pull the owner may already have counted these credits by hand.
    benefit = _match_benefit(db, card, name) if auto and "credit" in name else None
    if benefit is None:
        row.kind = "review"
    else:
        apply_credit(row, benefit, card, today)
    return row


def _pull(item: PlaidItem) -> tuple[list, list, list, str | None, str | None]:
    added, modified, removed = [], [], []
    cursor = item.transactions_cursor
    while True:
        page = plaid_service.transactions_sync(item, cursor)
        added += page.get("added", [])
        modified += page.get("modified", [])
        removed += page.get("removed", [])
        cursor = page.get("next_cursor") or cursor
        if not page.get("has_more"):
            return added, modified, removed, cursor, page.get("transactions_update_status")


def estimate_open_dates(item: PlaidItem, cards: list[Card], today: date) -> None:
    """Fill blank open dates from each account's oldest transaction. Called once
    the Item's full history is in, and only then: a date the owner clears later
    stays clear. A first transaction near the start of the history (what Plaid
    was asked for, or what the bank shared on its other accounts) means the card
    is older than it, so the date stays blank. The estimate counts toward 5/24
    but builds no fee schedule until the owner confirms it. Raises PlaidError."""
    blank = [c for c in cards if c.open_date is None]
    if not blank or not item.history_days:
        return
    start = plaid_service.earliest_transaction_date(item, None, today)
    if start is None:
        return
    requested = today - timedelta(days=item.history_days)
    margin = timedelta(days=ESTIMATE_EDGE_DAYS)
    for card in blank:
        found = plaid_service.earliest_transaction_date(item, card.plaid_account_id, today)
        if found is None:
            continue
        # shortcut: the card holding the Item's oldest transaction (always so in a
        # one-card bank) stays blank, since nothing shows whether the bank cut the
        # history there; upgrade if banks report how many days they shared.
        edge = max(requested, start)
        if found > edge + margin:
            card.open_date = found
            card.open_date_estimated = True


def sync_item(db: Session, item: PlaidItem) -> None:
    """Pull every page first, then apply and save the cursor in one commit,
    so a failure part way leaves the item where it was."""
    first = item.history_complete_at is None  # history still arriving: recent credits go to review
    added, modified, removed, cursor, status = _pull(item)
    complete = status == "HISTORICAL_UPDATE_COMPLETE"
    if first:
        # Warning, not info: with no logging config Python drops info lines.
        logger.warning("Plaid history for item %s: status=%s, %d new transactions", item.id, status, len(added))
    today = get_today(db, item.user_id)
    cards = {
        c.plaid_account_id: c
        for c in db.query(Card).filter(Card.plaid_item_id == item.id, Card.deleted_at.is_(None)).all()
    }
    ledger = lambda tid: db.query(PlaidTransaction).filter(PlaidTransaction.transaction_id == tid).first()  # noqa: E731

    for txn in removed:
        row = ledger(txn["transaction_id"])
        if row is not None:
            reverse(db, row, db.get(Card, row.card_id), item.user_id, today)
    dismissed, assigned = set(), {}  # the owner's earlier answers carry over
    restore = {}  # credits reverse() takes out below: transaction id -> (benefit id, period start)
    for txn in modified:  # modified = remove, then add again below
        row = ledger(txn["transaction_id"])
        if row is not None:
            if row.kind == "ignored":
                dismissed.add(row.transaction_id)
            elif row.kind == "credit" and row.applied_benefit_id:
                assigned[row.transaction_id] = row.applied_benefit_id
                if row.applied_amount:
                    restore[row.transaction_id] = (row.applied_benefit_id, row.applied_period_start)
            reverse(db, row, db.get(Card, row.card_id), item.user_id, today)
            db.delete(row)
            db.flush()
    for txn in added + modified:
        card = cards.get(txn.get("account_id"))
        if card is None or txn.get("pending") or ledger(txn["transaction_id"]) is not None:
            continue
        row = _add(db, item, card, txn, today, auto=not first)
        if row is not None and row.kind == "review":
            benefit = db.get(CardBenefit, assigned.get(row.transaction_id, 0))
            if row.transaction_id in dismissed:
                row.kind = "ignored"  # the owner already said "not a benefit"
            elif first and row.posted_date < today - timedelta(days=REVIEW_HISTORY_DAYS):
                row.kind = "ignored"
            elif benefit is not None and not benefit.retired and benefit.card_id == card.id:
                apply_credit(row, benefit, card, today)
        if row is not None and row.kind == "credit" and not row.applied_amount and row.transaction_id in restore:
            _restore_history(db, row, *restore[row.transaction_id])
        db.flush()

    item.transactions_cursor = cursor
    item.last_synced_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    if complete and first:
        try:
            estimate_open_dates(item, list(cards.values()), today)
        except plaid_service.PlaidError as err:
            # Stay in history mode so tomorrow's sync estimates again.
            db.rollback()
            logger.warning("Open date estimate failed for item %s: %s", item.id, err.error_code)
            return
        item.history_complete_at = item.last_synced_at
        db.commit()


def sync_all(db: Session) -> dict:
    """Sync every connection that is signed in. One failing bank doesn't stop
    the others; errors are logged by Plaid code only."""
    result = {"synced": 0, "login_required": 0, "failed": 0}
    for item in db.query(PlaidItem).filter(PlaidItem.status == "ok").order_by(PlaidItem.id).all():
        try:
            sync_item(db, item)
            result["synced"] += 1
        except plaid_service.PlaidError as err:
            db.rollback()
            if err.error_code == "ITEM_LOGIN_REQUIRED":
                item.status = "login_required"
                db.commit()
                result["login_required"] += 1
            else:
                logger.error("Plaid sync failed for item %s: %s", item.id, err.error_code)
                result["failed"] += 1
        except VaultDecryptionError:
            db.rollback()
            logger.error("Plaid sync failed for item %s: token undecryptable", item.id)
            result["failed"] += 1
        except Exception as err:  # a bad row or a concurrent run fails this bank only
            db.rollback()
            logger.error("Plaid sync failed for item %s: %s", item.id, type(err).__name__)
            result["failed"] += 1
    return result


if __name__ == "__main__":
    # Docker's daily job: `docker compose exec -T backend python -m app.services.plaid_sync`
    from app.database import SessionLocal
    from app.routers.auth import _get_auth_mode

    with SessionLocal() as session:
        if not plaid_service.plaid_enabled(_get_auth_mode(session)):
            raise SystemExit("Bank sync is off (Plaid keys missing, or open auth mode)")
        print(sync_all(session))
