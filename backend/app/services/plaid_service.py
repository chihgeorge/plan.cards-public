"""Plaid bank sync: HTTP calls, access-token storage and account matching.

Plain JSON POSTs with httpx, no Plaid SDK (the hosted backend is close to
Vercel's function size limit). The access token is the most sensitive value in
this app: it is encrypted with the card vault key as soon as it arrives and is
never logged, returned, exported or put in an error message. PlaidError carries
only Plaid's error code and type, never the request or response body.
"""
import difflib
import logging
import re
from datetime import date, timedelta

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.models.card import Card
from app.models.plaid import PlaidItem
from app.services.card_vault_crypto import VaultDecryptionError, decrypt_field, encrypt_field
from app.services.template_loader import get_all_templates

_BASE_URLS = {
    "sandbox": "https://sandbox.plaid.com",
    "production": "https://production.plaid.com",
}
logger = logging.getLogger(__name__)
_TABLE = "plaid_items"
HISTORY_DAYS = 730  # days_requested for new Items
_COLUMN = "access_token_enc"
# Below this similarity no template is suggested; the owner picks one by hand.
TEMPLATE_MATCH_THRESHOLD = 0.5
TEMPLATE_TIE_MARGIN = 0.05  # closer than this to the runner-up: ask, do not guess
# Institution names that do not contain the template issuer's name.
_ISSUER_ALIASES = {"american express": "amex"}


class PlaidError(Exception):
    def __init__(self, error_code: str, error_type: str = ""):
        super().__init__(error_code)
        self.error_code = error_code
        self.error_type = error_type


def plaid_configured() -> bool:
    return bool(settings.plaid_client_id and settings.plaid_secret and settings.plaid_env in _BASE_URLS)


def plaid_enabled(auth_mode: str) -> bool:
    """Bank sync needs Plaid keys and real sign-in: in open mode anyone who can
    reach the server is the admin (design D11)."""
    return plaid_configured() and auth_mode != "open"


def _post(path: str, body: dict) -> dict:
    if not (settings.plaid_client_id and settings.plaid_secret and settings.plaid_env in _BASE_URLS):
        # Keys removed after a bank was connected: nothing can reach Plaid.
        raise PlaidError("PLAID_NOT_CONFIGURED")
    payload = {"client_id": settings.plaid_client_id, "secret": settings.plaid_secret, **body}
    try:
        resp = httpx.post(_BASE_URLS[settings.plaid_env] + path, json=payload, timeout=30)
    except httpx.HTTPError:
        raise PlaidError("NETWORK_ERROR") from None
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code != 200:
        raise PlaidError(str(data.get("error_code") or resp.status_code), str(data.get("error_type") or ""))
    return data


def create_link_token(user_id: int, item: PlaidItem | None = None, add_accounts: bool = False) -> str:
    """With an item, the token opens Link in update mode to sign in to that
    bank again; the access token stays the same, so nothing is exchanged.
    add_accounts also lets the user share accounts opened since connecting."""
    body = {
        "client_name": "plan.cards",
        "language": "en",
        "country_codes": ["US"],
        "user": {"client_user_id": str(user_id)},
    }
    if item is not None:
        body["access_token"] = access_token_for(item)
        if add_accounts:
            body["update"] = {"account_selection_enabled": True}
    else:
        body["products"] = ["transactions"]
        # The first pull happens on the daily sync, not right after connecting (D10).
        # Plaid's maximum, so a card's open date can be estimated from its first
        # transaction. Fixed per Item: older Items keep their 90 days.
        body["transactions"] = {"days_requested": HISTORY_DAYS}
    return _post("/link/token/create", body)["link_token"]


def exchange_public_token(public_token: str) -> tuple[str, str]:
    """Returns (access_token, item_id)."""
    data = _post("/item/public_token/exchange", {"public_token": public_token})
    return data["access_token"], data["item_id"]


def store_access_token(item: PlaidItem, access_token: str) -> None:
    """Encrypt the token bound to this row; the item must already have an id."""
    item.access_token_enc = encrypt_field(
        access_token, table=_TABLE, column=_COLUMN, pk=item.id, binding=item.item_id
    )


def access_token_for(item: PlaidItem) -> str:
    return decrypt_field(
        item.access_token_enc, table=_TABLE, column=_COLUMN, pk=item.id, binding=item.item_id
    )


def earliest_transaction_date(item: PlaidItem, account_id: str | None, today: date) -> date | None:
    """Date of the oldest transaction Plaid holds for one account (every account
    of the Item when account_id is None), or None when there is none. A Plaid
    error is raised so the caller can try again later. Plaid returns newest
    first, so read the count, then the last one."""
    body = {
        "access_token": access_token_for(item),
        "start_date": (today - timedelta(days=3650)).isoformat(),
        "end_date": today.isoformat(),
    }
    scope = {"account_ids": [account_id]} if account_id else {}
    try:
        first = _post("/transactions/get", {**body, "options": {**scope, "count": 1}})
        total = int(first.get("total_transactions") or 0)
        if total == 0:
            return None
        last = _post("/transactions/get", {**body, "options": {**scope, "count": 1, "offset": total - 1}})
        return date.fromisoformat(last["transactions"][0]["date"])
    except (KeyError, IndexError, TypeError, ValueError):
        return None


# Plaid answers these when the Item is already gone, which is what we wanted.
_ALREADY_REMOVED = {"ITEM_NOT_FOUND", "INVALID_ACCESS_TOKEN"}


def remove_access_token(access_token: str) -> None:
    """Delete the Item at Plaid so it stops billing. Raises PlaidError."""
    try:
        _post("/item/remove", {"access_token": access_token})
    except PlaidError as err:
        if err.error_code not in _ALREADY_REMOVED:
            raise


def remove_item(item: PlaidItem) -> None:
    """Remove a stored connection at Plaid. A token that can't be decrypted
    (encryption key lost) can never be used again, so there is nothing to
    remove and the caller may drop the row."""
    try:
        access_token = access_token_for(item)
    except VaultDecryptionError:
        logger.warning("Plaid item %s: token undecryptable, not removed at Plaid", item.id)
        return
    remove_access_token(access_token)


def disconnect_item(db: Session, item: PlaidItem) -> None:
    """Remove the Item at Plaid, clear its cards' links and delete the row
    (cascading its ledger). Raises PlaidError before touching the database.
    The caller commits."""
    remove_item(item)
    db.query(Card).filter(Card.plaid_item_id == item.id).update(
        {Card.plaid_account_id: None, Card.plaid_item_id: None}, synchronize_session=False)
    # Links from 1.6.0 that the migration could not assign to a connection
    db.query(Card).filter(
        Card.profile_id == item.profile_id, Card.plaid_item_id.is_(None), Card.plaid_account_id.isnot(None)
    ).update({Card.plaid_account_id: None}, synchronize_session=False)
    db.delete(item)


def transactions_sync(item: PlaidItem, cursor: str | None) -> dict:
    """One page of /transactions/sync: added, modified, removed, next_cursor, has_more."""
    body = {"access_token": access_token_for(item), "count": 500}
    if cursor:
        body["cursor"] = cursor
    return _post("/transactions/sync", body)


def get_credit_accounts(item: PlaidItem) -> list[dict]:
    """Credit accounts of the item, trimmed to the fields the import screen uses."""
    data = _post("/accounts/get", {"access_token": access_token_for(item)})
    accounts = []
    for a in data.get("accounts", []):
        if a.get("type") != "credit":
            continue
        limit = (a.get("balances") or {}).get("limit")
        accounts.append({
            "account_id": a["account_id"],
            "name": a.get("official_name") or a.get("name") or "Credit card",
            "mask": a.get("mask"),
            "credit_limit": round(limit) if limit and limit > 0 else None,
        })
    return accounts


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", text.lower()).strip()


def issuer_templates(institution_name: str | None) -> list:
    if not institution_name:
        return []
    inst = _norm(institution_name)
    inst = f" {_ISSUER_ALIASES.get(inst, inst)} "
    # Whole words: "platypus bank" contains the letters "us bank", and
    # "citizens" starts with "citi".
    return [t for t in get_all_templates() if _norm(t.issuer) and f" {_norm(t.issuer)} " in inst]


# Words that say nothing about which card it is.
_GENERIC_WORDS = {"card", "credit", "the", "visa", "mastercard", "signature", "infinite", "world", "elite", "by", "from", "of"}


def _word_match(a: str, b: str) -> bool:
    """Same word, an abbreviation of it ("pref"), or a near-miss spelling."""
    if a == b or (len(a) >= 3 and b.startswith(a)) or (len(b) >= 3 and a.startswith(b)):
        return True
    return min(len(a), len(b)) >= 4 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def _words(text: str, drop: set[str]) -> list[str]:
    # dict.fromkeys: unique words in order, so "GOLD GOLD" cannot score above 1.
    return list(dict.fromkeys(w for w in _norm(text).split() if w not in _GENERIC_WORDS and w not in drop))


def template_score(account_name: str, template, institution_name: str | None = None) -> float:
    """0..1 fuzzy similarity of a bank's account name to a template.

    Word overlap (with abbreviations and typos) catches "SAPPHIRE PREF" for
    "Chase Sapphire Preferred"; whole-string similarity is the fallback.
    """
    issuer = _norm(template.issuer)
    drop = set(issuer.split()) | set(_norm(institution_name or "").split())
    drop |= {w for k, v in _ISSUER_ALIASES.items() if v == issuer for w in k.split()}
    a, b = _words(account_name, drop), _words(template.name, drop)
    if a and b:
        # Smaller side's count: "SAPP SAPPHIRE" matches "sapphire" once, not twice.
        matched = min(sum(1 for w in a if any(_word_match(w, x) for x in b)),
                      sum(1 for x in b if any(_word_match(w, x) for w in a)))
        overlap = 2 * matched / (len(a) + len(b))
    else:
        overlap = 0.0
    whole = difflib.SequenceMatcher(None, " ".join(a), " ".join(b)).ratio() if a and b else 0.0
    return max(overlap, whole)


def suggest_template(account_name: str, templates: list, institution_name: str | None = None):
    """Best template by fuzzy similarity, or None below the threshold or when
    two cards fit about equally ("SAPPHIRE": Preferred or Reserve)."""
    scores = sorted((template_score(account_name, t, institution_name), i) for i, t in enumerate(templates))
    if not scores or scores[-1][0] < TEMPLATE_MATCH_THRESHOLD:
        return None
    if len(scores) > 1 and scores[-1][0] - scores[-2][0] < TEMPLATE_TIE_MARGIN:
        return None
    return templates[scores[-1][1]]


def accounts_with_suggestions(db: Session, item: PlaidItem) -> list[dict]:
    """The import screen's rows: each credit account, the card it is linked to
    (if any), and a suggested existing card (same last digits) or template."""
    accounts = get_credit_accounts(item)
    cards = (
        db.query(Card)
        .filter(Card.profile_id == item.profile_id, Card.deleted_at.is_(None))
        .all()
    )
    templates = issuer_templates(item.institution_name)
    for acc in accounts:
        linked = next((c for c in cards if c.plaid_account_id == acc["account_id"]), None)
        acc["linked_card_id"] = linked.id if linked else None
        acc["suggestion"] = None
        if linked:
            continue
        match = next(
            (c for c in cards if c.plaid_account_id is None and acc["mask"] and c.last_digits == acc["mask"]),
            None,
        )
        if match:
            acc["suggestion"] = {"kind": "existing", "card_id": match.id, "name": match.card_name}
            continue
        tmpl = suggest_template(acc["name"], templates, item.institution_name)
        if tmpl:
            acc["suggestion"] = {"kind": "template", "template_id": tmpl.id, "name": tmpl.name}
    return accounts
