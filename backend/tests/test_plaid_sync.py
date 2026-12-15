"""Daily bank sync (design T4) with Plaid faked at plaid_service._post.

Plaid amounts: positive = charge, negative = credit or payment.
"""
import logging
import secrets
from datetime import date, timedelta

import pytest

from app.config import settings
from app.models.card import Card
from app.models.card_benefit import BenefitUsagePeriod, CardBenefit
from app.models.card_event import CardEvent
from app.models.plaid import PlaidCreditRule, PlaidItem, PlaidTransaction
from app.routers import plaid as plaid_router
from app.services import benefit_service, plaid_service, plaid_sync

PLAID_ACCESS = "plaid-access-value-" + secrets.token_hex(8)
CRON_VALUE = secrets.token_hex(16)
ACCOUNTS = [{"account_id": "acc-1", "type": "credit", "name": "Card", "mask": "1111", "balances": {}}]


@pytest.fixture
def plaid(monkeypatch):
    monkeypatch.setattr(settings, "plaid_client_id", secrets.token_hex(8))
    monkeypatch.setattr(settings, "plaid_secret", secrets.token_hex(8))
    monkeypatch.setattr(settings, "plaid_env", "sandbox")
    monkeypatch.setattr(settings, "cron_secret", CRON_VALUE)
    # txn_dates: account id -> posted dates, newest first, as /transactions/get orders them.
    state = {"pages": [], "sync_error": None, "today": date(2026, 11, 20), "txn_dates": {}, "txn_error": None}

    def _post(path, body):
        if path == "/item/public_token/exchange":
            return {"access_token": PLAID_ACCESS, "item_id": "item-" + body["public_token"]}
        if path == "/accounts/get":
            return {"accounts": ACCOUNTS}
        if path == "/transactions/sync":
            assert body["access_token"] == PLAID_ACCESS
            if state["sync_error"]:
                raise plaid_service.PlaidError(state["sync_error"])
            page = state["pages"].pop(0) if state["pages"] else {}
            return {"added": [], "modified": [], "removed": [], "has_more": False,
                    "transactions_update_status": "HISTORICAL_UPDATE_COMPLETE",
                    "next_cursor": "cur-" + secrets.token_hex(2), **page}
        if path == "/transactions/get":
            assert body["access_token"] == PLAID_ACCESS
            if state["txn_error"]:
                raise plaid_service.PlaidError(state["txn_error"])
            opts = body["options"]
            if "account_ids" in opts:
                dates = state["txn_dates"].get(opts["account_ids"][0], [])
            else:  # every account of the Item
                dates = sorted((d for ds in state["txn_dates"].values() for d in ds), reverse=True)
            page = dates[opts.get("offset", 0):][:opts["count"]]
            return {"total_transactions": len(dates), "transactions": [{"date": d} for d in page]}
        raise AssertionError(f"unexpected Plaid call {path}")

    monkeypatch.setattr(plaid_service, "_post", _post)
    for mod in (plaid_sync, plaid_router, benefit_service):
        monkeypatch.setattr(mod, "get_today", lambda db, user_id=None: state["today"])
    return state


def _txn(tid, amount, name, day="2026-11-10", category=None, account="acc-1", pending=False):
    t = {"transaction_id": tid, "account_id": account, "amount": amount, "name": name,
         "merchant_name": None, "date": day, "pending": pending}
    if category:
        t["personal_finance_category"] = {"primary": category}
    return t


@pytest.fixture
def linked(client, auth_headers, plaid):
    """A connected bank with one card ($95 fee, $15 monthly credit) linked to acc-1."""
    pid = client.post("/api/profiles", json={"name": "George"}, headers=auth_headers).json()["id"]
    card = client.post("/api/cards", headers=auth_headers, json={
        "profile_id": pid, "card_name": "Test Card", "issuer": "Chase",
        "annual_fee": 95, "open_date": "2024-11-15",
    })
    assert card.status_code == 201, card.text
    card_id = card.json()["id"]
    benefit = client.post(f"/api/cards/{card_id}/benefits", headers=auth_headers, json={
        "benefit_name": "Dining credit", "benefit_amount": 1500, "frequency": "monthly"})
    assert benefit.status_code == 201, benefit.text
    item_id = client.post("/api/plaid/exchange", headers=auth_headers, json={
        "profile_id": pid, "public_token": "pub-1", "institution_name": "Chase"}).json()["item"]["id"]
    r = client.post(f"/api/plaid/items/{item_id}/import", headers=auth_headers, json={
        "accounts": [{"account_id": "acc-1", "action": "link", "card_id": card_id}]})
    assert r.status_code == 200, r.text
    return {"card_id": card_id, "benefit_id": benefit.json()["id"], "item_id": item_id}


def _sync(client, plaid, *pages):
    plaid["pages"] = list(pages)
    r = client.get("/api/cron/plaid-sync", headers={"Authorization": f"Bearer {CRON_VALUE}"})
    assert r.status_code == 200, r.text
    return r.json()


def _past_first_sync(db, item_id):
    """Credits apply on their own only once a connection's history is in."""
    item = db.get(PlaidItem, item_id)
    item.transactions_cursor = "cur-0"
    item.history_complete_at = item.created_at
    db.commit()


def _used(db, benefit_id):
    db.expire_all()
    return db.get(CardBenefit, benefit_id).amount_used


def _review(client, headers):
    r = client.get("/api/plaid/review", headers=headers)
    assert r.status_code == 200
    return r.json()


def test_payments_never_reach_the_review_list(client, auth_headers, plaid, linked):
    _sync(client, plaid, {"added": [
        _txn("t1", -500.0, "Payment Thank You", category="LOAN_PAYMENTS"),
        _txn("t2", -200.0, "Transfer", category="TRANSFER_IN"),
        _txn("t3", -300.0, "AUTOPAY PAYMENT 1234"),  # no category: the name decides
    ]})
    assert _review(client, auth_headers) == []


def test_refund_goes_to_review_and_assigning_teaches_the_next_sync(
        client, auth_headers, plaid, linked, db_session):
    _sync(client, plaid, {"added": [_txn("t1", -10.0, "GRUBHUB CREDIT 8XK2", category="GENERAL_MERCHANDISE")]})
    [row] = _review(client, auth_headers)
    assert row["amount"] == 1000 and row["card_id"] == linked["card_id"]
    assert [b["id"] for b in row["benefits"]] == [linked["benefit_id"]]

    r = client.post(f"/api/plaid/review/{row['id']}/assign", headers=auth_headers,
                    json={"benefit_id": linked["benefit_id"]})
    assert r.status_code == 204
    assert _used(db_session, linked["benefit_id"]) == 1000
    assert _review(client, auth_headers) == []

    # Same merchant with a different reference number: applied on its own, capped at $15.
    _sync(client, plaid, {"added": [_txn("t2", -10.0, "GRUBHUB CREDIT 9QQ1", day="2026-11-12")]})
    assert _review(client, auth_headers) == []
    assert _used(db_session, linked["benefit_id"]) == 1500


def test_dismiss_and_assign_check_ownership(client, auth_headers, plaid, linked, db_session):
    _sync(client, plaid, {"added": [_txn("t1", -25.0, "STORE REFUND")]})
    [row] = _review(client, auth_headers)
    other = client.post("/api/cards", headers=auth_headers, json={
        "profile_id": db_session.get(Card, linked["card_id"]).profile_id,
        "card_name": "Other", "issuer": "Chase", "open_date": "2024-01-01"}).json()["id"]
    foreign = client.post(f"/api/cards/{other}/benefits", headers=auth_headers, json={
        "benefit_name": "X", "benefit_amount": 500, "frequency": "monthly"}).json()["id"]
    r = client.post(f"/api/plaid/review/{row['id']}/assign", headers=auth_headers, json={"benefit_id": foreign})
    assert r.status_code == 404
    assert client.post(f"/api/plaid/review/{row['id']}/dismiss", headers=auth_headers).status_code == 204
    assert _review(client, auth_headers) == []
    assert client.post(f"/api/plaid/review/{row['id']}/dismiss", headers=auth_headers).status_code == 404


def test_sync_twice_raises_usage_once(client, auth_headers, plaid, linked, db_session):
    rule_txn = _txn("t1", -10.0, "GRUBHUB CREDIT")
    _sync(client, plaid, {"added": [rule_txn]})
    [row] = _review(client, auth_headers)
    client.post(f"/api/plaid/review/{row['id']}/assign", headers=auth_headers,
                json={"benefit_id": linked["benefit_id"]})
    _sync(client, plaid, {"added": [rule_txn]})
    assert _used(db_session, linked["benefit_id"]) == 1000
    assert db_session.query(PlaidTransaction).count() == 1


def _assigned_credit(client, auth_headers, plaid, linked, tid="t1", amount=-10.0, day="2026-11-10"):
    _sync(client, plaid, {"added": [_txn(tid, amount, "GRUBHUB CREDIT", day=day)]})
    [row] = _review(client, auth_headers)
    client.post(f"/api/plaid/review/{row['id']}/assign", headers=auth_headers,
                json={"benefit_id": linked["benefit_id"]})


def test_deleting_a_benefit_drops_its_rule(client, auth_headers, plaid, linked, db_session):
    """D8: a rule never outlives its benefit (FK cascade on SQLite and Postgres)."""
    _assigned_credit(client, auth_headers, plaid, linked)
    assert db_session.query(PlaidCreditRule).filter_by(benefit_id=linked["benefit_id"]).count() == 1
    r = client.delete(f"/api/cards/{linked['card_id']}/benefits/{linked['benefit_id']}", headers=auth_headers)
    assert r.status_code == 204
    db_session.expire_all()
    assert db_session.query(PlaidCreditRule).filter_by(benefit_id=linked["benefit_id"]).count() == 0


def test_removed_credit_is_taken_back(client, auth_headers, plaid, linked, db_session):
    _assigned_credit(client, auth_headers, plaid, linked)
    _sync(client, plaid, {"removed": [{"transaction_id": "t1"}]})
    assert _used(db_session, linked["benefit_id"]) == 0


def test_rollover_reversal_leaves_the_new_period_alone(client, auth_headers, plaid, linked, db_session):
    _assigned_credit(client, auth_headers, plaid, linked)
    plaid["today"] = date(2026, 12, 5)
    client.put(f"/api/cards/{linked['card_id']}/benefits/{linked['benefit_id']}/usage",
               headers=auth_headers, json={"amount_used": 700})
    _sync(client, plaid, {"removed": [{"transaction_id": "t1"}]})
    assert _used(db_session, linked["benefit_id"]) == 700  # December untouched (D12)


def _history(db, benefit_id, start):
    db.expire_all()
    row = db.query(BenefitUsagePeriod).filter_by(benefit_id=benefit_id, period_start=start).one()
    return row.amount_used


# Value: protects=a credit the bank takes back after rollover leaves "Credits Used" too; fails_when=reverse only adjusts the current period; why_new=the rollover test checks only December; seam=none; no_claim=none beyond protects
def test_rollover_reversal_takes_the_credit_out_of_history(client, auth_headers, plaid, linked, db_session):
    _assigned_credit(client, auth_headers, plaid, linked)
    client.put(f"/api/cards/{linked['card_id']}/benefits/{linked['benefit_id']}/usage",
               headers=auth_headers, json={"amount_used": 1200})  # $10 credit plus $2 by hand
    plaid["today"] = date(2026, 12, 5)
    client.put(f"/api/cards/{linked['card_id']}/benefits/{linked['benefit_id']}/usage",
               headers=auth_headers, json={"amount_used": 700})
    assert _history(db_session, linked["benefit_id"], date(2026, 11, 1)) == 1200
    _sync(client, plaid, {"removed": [{"transaction_id": "t1"}]})
    assert _history(db_session, linked["benefit_id"], date(2026, 11, 1)) == 200
    assert _used(db_session, linked["benefit_id"]) == 700


def test_rollover_reversal_never_takes_history_below_zero(client, auth_headers, plaid, linked, db_session):
    _assigned_credit(client, auth_headers, plaid, linked)
    plaid["today"] = date(2026, 12, 5)
    r = client.put(f"/api/cards/{linked['card_id']}/benefits/{linked['benefit_id']}/history",
                   headers=auth_headers, json={"period_start": "2026-11-01", "amount_used": 300})
    assert r.status_code == 200, r.text
    _sync(client, plaid, {"removed": [{"transaction_id": "t1"}]})
    assert _history(db_session, linked["benefit_id"], date(2026, 11, 1)) == 0


# Value: protects=a credit the bank only modifies after rollover stays in that period's "Credits Used", at its new amount; fails_when=the re-add after reverse puts nothing back into history; why_new=the modified test never crosses a rollover; seam=none; no_claim=real Plaid modified payloads (mocked sync pages)
def test_modified_credit_after_rollover_stays_in_history(client, auth_headers, plaid, linked, db_session):
    _assigned_credit(client, auth_headers, plaid, linked)
    client.put(f"/api/cards/{linked['card_id']}/benefits/{linked['benefit_id']}/usage",
               headers=auth_headers, json={"amount_used": 1200})  # $10 credit plus $2 by hand
    plaid["today"] = date(2026, 12, 5)
    client.put(f"/api/cards/{linked['card_id']}/benefits/{linked['benefit_id']}/usage",
               headers=auth_headers, json={"amount_used": 700})
    _sync(client, plaid, {"modified": [_txn("t1", -10.0, "GRUBHUB CREDIT")]})
    assert _history(db_session, linked["benefit_id"], date(2026, 11, 1)) == 1200
    _sync(client, plaid, {"modified": [_txn("t1", -4.0, "GRUBHUB CREDIT")]})
    assert _history(db_session, linked["benefit_id"], date(2026, 11, 1)) == 600
    assert _used(db_session, linked["benefit_id"]) == 700
    _sync(client, plaid, {"modified": [_txn("t1", -20.0, "GRUBHUB CREDIT")]})
    assert _history(db_session, linked["benefit_id"], date(2026, 11, 1)) == 1500  # capped at the $15 benefit
    _sync(client, plaid, {"removed": [{"transaction_id": "t1"}]})
    assert _history(db_session, linked["benefit_id"], date(2026, 11, 1)) == 200


# Value: protects=a modified credit that now matches another benefit is not put back on the old benefit's history; fails_when=the re-add restores history without checking which benefit the credit went to; why_new=no test moves a credit between benefits; seam=none; no_claim=how an owner repoints a rule in the UI (the rule row is edited directly here)
def test_modified_credit_that_moved_to_another_benefit_leaves_the_old_history(
        client, auth_headers, plaid, linked, db_session):
    _assigned_credit(client, auth_headers, plaid, linked)
    other = client.post(f"/api/cards/{linked['card_id']}/benefits", headers=auth_headers, json={
        "benefit_name": "Travel credit", "benefit_amount": 1500, "frequency": "monthly"}).json()["id"]
    plaid["today"] = date(2026, 12, 5)
    client.put(f"/api/cards/{linked['card_id']}/benefits/{linked['benefit_id']}/usage",
               headers=auth_headers, json={"amount_used": 0})
    db_session.query(PlaidCreditRule).update({"benefit_id": other})
    db_session.commit()
    _sync(client, plaid, {"modified": [_txn("t1", -10.0, "GRUBHUB CREDIT")]})
    assert _history(db_session, linked["benefit_id"], date(2026, 11, 1)) == 0
    assert db_session.query(PlaidTransaction).one().applied_benefit_id == other


# Value: protects=a credit whose date the bank moves into the current, already full period is not counted in the old period; fails_when=the re-add restores history without checking the credit's new date; why_new=no modified test changes the posted date; seam=none; no_claim=whether Plaid ever moves a posted date across months (mocked sync pages)
def test_modified_credit_moved_into_a_full_current_period_leaves_the_old_history(
        client, auth_headers, plaid, linked, db_session):
    _assigned_credit(client, auth_headers, plaid, linked)
    plaid["today"] = date(2026, 12, 5)
    client.put(f"/api/cards/{linked['card_id']}/benefits/{linked['benefit_id']}/usage",
               headers=auth_headers, json={"amount_used": 1500})
    _sync(client, plaid, {"modified": [_txn("t1", -10.0, "GRUBHUB CREDIT", day="2026-12-02")]})
    assert _history(db_session, linked["benefit_id"], date(2026, 11, 1)) == 0
    assert _used(db_session, linked["benefit_id"]) == 1500


# Value: protects=a modified credit returns to its own period after the benefit's frequency changed; fails_when=the re-add picks a history row by date range, which overlaps once the frequency is longer; why_new=no modified test changes the frequency; seam=none; no_claim=the frequency-change API path (the frequency and the older history row are written directly)
def test_modified_credit_after_a_frequency_change_returns_to_its_own_period(
        client, auth_headers, plaid, linked, db_session):
    _assigned_credit(client, auth_headers, plaid, linked)
    db_session.add(BenefitUsagePeriod(benefit_id=linked["benefit_id"], period_start=date(2026, 10, 1), amount_used=300))
    db_session.commit()
    plaid["today"] = date(2027, 1, 5)
    client.put(f"/api/cards/{linked['card_id']}/benefits/{linked['benefit_id']}/usage",
               headers=auth_headers, json={"amount_used": 0})
    db_session.get(CardBenefit, linked["benefit_id"]).frequency = "quarterly"
    db_session.commit()
    _sync(client, plaid, {"modified": [_txn("t1", -10.0, "GRUBHUB CREDIT")]})
    assert _history(db_session, linked["benefit_id"], date(2026, 11, 1)) == 1000
    assert _history(db_session, linked["benefit_id"], date(2026, 10, 1)) == 300


# Value: protects=a removed credit leaves history when the daily sync is the first thing to roll the period; fails_when=the row the rollover saves inside reverse is not the one lowered; why_new=the other rollover tests roll over through the usage API first; seam=none; no_claim=Postgres flush order (SQLite here, CI runs Postgres)
def test_reversal_that_rolls_the_period_itself_takes_the_credit_out_of_history(
        client, auth_headers, plaid, linked, db_session):
    _assigned_credit(client, auth_headers, plaid, linked)
    plaid["today"] = date(2026, 12, 5)
    _sync(client, plaid, {"removed": [{"transaction_id": "t1"}]})
    assert _history(db_session, linked["benefit_id"], date(2026, 11, 1)) == 0
    assert _used(db_session, linked["benefit_id"]) == 0


def test_modified_credit_is_reapplied_with_the_new_amount(client, auth_headers, plaid, linked, db_session):
    _assigned_credit(client, auth_headers, plaid, linked)
    _sync(client, plaid, {"modified": [_txn("t1", -4.0, "GRUBHUB CREDIT")]})
    assert _used(db_session, linked["benefit_id"]) == 400


def test_credit_from_an_earlier_period_is_recorded_but_not_applied(
        client, auth_headers, plaid, linked, db_session):
    _assigned_credit(client, auth_headers, plaid, linked, day="2026-10-28")
    assert _used(db_session, linked["benefit_id"]) == 0
    assert db_session.query(PlaidTransaction).one().applied_amount == 0


def test_pending_and_unlinked_transactions_are_skipped(client, auth_headers, plaid, linked, db_session):
    _sync(client, plaid, {"added": [
        _txn("t1", -10.0, "REFUND", pending=True),
        _txn("t2", -10.0, "REFUND", account="acc-other"),
        _txn("t3", 42.0, "COFFEE"),  # an ordinary purchase is not recorded
    ]})
    assert db_session.query(PlaidTransaction).count() == 0


def _fee_events(db, card_id):
    db.expire_all()
    return (db.query(CardEvent)
            .filter(CardEvent.card_id == card_id, CardEvent.event_type == "annual_fee_posted")
            .order_by(CardEvent.event_date).all())


def test_real_fee_replaces_the_approximate_event_and_reversal_recalculates(
        client, auth_headers, plaid, linked, db_session):
    before = _fee_events(db_session, linked["card_id"])
    assert any((e.metadata_json or {}).get("approximate_date") for e in before)
    approx = [e for e in before if (e.metadata_json or {}).get("approximate_date")][-1]
    approx_id, approx_date = approx.id, approx.event_date

    # A few days before the estimate, never after today: a fee dated in the future
    # anchors the next fee date on itself (the run failed on Dec 15 when approx was today).
    posted = approx_date - timedelta(days=3)
    _sync(client, plaid, {"added": [_txn("fee", 95.0, "ANNUAL MEMBERSHIP FEE", day=posted.isoformat())]})
    events = _fee_events(db_session, linked["card_id"])
    real = [e for e in events if e.event_date == posted]
    assert len(real) == 1 and not (real[0].metadata_json or {}).get("approximate_date")
    assert approx_id not in [e.id for e in events]
    card = db_session.get(Card, linked["card_id"])
    assert card.annual_fee_date is not None and card.annual_fee_date > posted

    _sync(client, plaid, {"removed": [{"transaction_id": "fee"}]})
    events = _fee_events(db_session, linked["card_id"])
    assert posted not in [e.event_date for e in events]
    assert db_session.get(Card, linked["card_id"]).annual_fee_date is not None


def test_exact_fee_event_already_there_is_kept(client, auth_headers, plaid, linked, db_session):
    r = client.post(f"/api/cards/{linked['card_id']}/events", headers=auth_headers, json={
        "event_type": "annual_fee_posted", "event_date": "2026-11-15", "metadata_json": {"annual_fee": 95}})
    assert r.status_code == 201, r.text
    count = len(_fee_events(db_session, linked["card_id"]))
    _sync(client, plaid, {"added": [_txn("fee", 95.0, "ANNUAL FEE", day="2026-11-16")]})
    assert len(_fee_events(db_session, linked["card_id"])) == count


def test_fee_with_the_wrong_amount_is_not_a_fee(client, auth_headers, plaid, linked, db_session):
    count = len(_fee_events(db_session, linked["card_id"]))
    _sync(client, plaid, {"added": [_txn("fee", 550.0, "ANNUAL FEE")]})
    assert len(_fee_events(db_session, linked["card_id"])) == count


def test_login_required_marks_the_item_and_keeps_the_cursor(client, auth_headers, plaid, linked, db_session):
    plaid["sync_error"] = "ITEM_LOGIN_REQUIRED"
    assert _sync(client, plaid) == {"synced": 0, "login_required": 1, "failed": 0}
    db_session.expire_all()
    item = db_session.get(PlaidItem, linked["item_id"])
    assert item.status == "login_required" and item.transactions_cursor is None
    # Not retried until the owner reconnects.
    assert _sync(client, plaid) == {"synced": 0, "login_required": 0, "failed": 0}


def test_sync_saves_cursor_and_time(client, auth_headers, plaid, linked, db_session):
    assert _sync(client, plaid, {"next_cursor": "c-1"})["synced"] == 1
    db_session.expire_all()
    item = db_session.get(PlaidItem, linked["item_id"])
    assert item.transactions_cursor == "c-1" and item.last_synced_at is not None


def test_token_never_in_cron_output_or_logs(client, auth_headers, plaid, linked, caplog):
    plaid["sync_error"] = "INTERNAL_SERVER_ERROR"
    with caplog.at_level(logging.DEBUG):
        out = client.get("/api/cron/plaid-sync", headers={"Authorization": f"Bearer {CRON_VALUE}"})
    assert out.json()["failed"] == 1
    assert PLAID_ACCESS not in out.text and PLAID_ACCESS not in caplog.text


@pytest.mark.parametrize("header", [None, "Bearer wrong", CRON_VALUE])
def test_cron_needs_the_bearer(client, plaid, header):
    r = client.get("/api/cron/plaid-sync", headers={"Authorization": header} if header else {})
    assert r.status_code == 404


def test_cron_is_off_without_a_secret(client, plaid, monkeypatch, setup_complete):
    monkeypatch.setattr(settings, "cron_secret", "")
    assert client.get("/api/cron/plaid-sync", headers={"Authorization": "Bearer "}).status_code == 404


def test_cron_is_off_in_open_mode(client, plaid):
    r = client.get("/api/cron/plaid-sync", headers={"Authorization": f"Bearer {CRON_VALUE}"})
    assert r.status_code == 404


def test_cron_skips_the_proxy_secret(client, auth_headers, plaid, linked, monkeypatch):
    monkeypatch.setattr(settings, "proxy_secret", secrets.token_hex(8))
    assert client.get("/api/plaid/items", headers=auth_headers).status_code == 404
    r = client.get("/api/cron/plaid-sync", headers={"Authorization": f"Bearer {CRON_VALUE}"})
    assert r.status_code == 200


def test_normalize_name_drops_reference_codes():
    assert plaid_sync.normalize_name("UBER *EATS 8XK2 #1234") == "uber eats"


def test_template_pattern_applies_without_review(client, auth_headers, plaid, linked, db_session, monkeypatch):
    from app.schemas.template import CardTemplateOut
    tmpl = CardTemplateOut.model_validate({
        "id": "test/card", "name": "Test Card", "issuer": "Chase",
        "benefits": {"credits": [{"name": "Dining credit", "amount": 15, "frequency": "monthly",
                                  "transaction_patterns": ["GrubHub"]}]},
    })
    monkeypatch.setattr(plaid_sync, "get_template", lambda tid: tmpl if tid == "test/card" else None)
    card = db_session.get(Card, linked["card_id"])
    card.template_id = "test/card"
    db_session.commit()
    _past_first_sync(db_session, linked["item_id"])
    _sync(client, plaid, {"added": [_txn("t1", -10.0, "GRUBHUB CREDIT 77A")]})
    assert _review(client, auth_headers) == []
    assert _used(db_session, linked["benefit_id"]) == 1000


# Value: protects=a connection's first 90-day pull never adds to usage the owner may have entered by hand (first link or reconnect); fails_when=matched credits apply on the first pull; why_new=pass-4 red team found the double count; seam=get_template patched; no_claim=real Plaid history
def test_first_sync_sends_matched_credits_to_review(client, auth_headers, plaid, linked, db_session, monkeypatch):
    from app.schemas.template import CardTemplateOut
    tmpl = CardTemplateOut.model_validate({
        "id": "test/card", "name": "Test Card", "issuer": "Chase",
        "benefits": {"credits": [{"name": "Dining credit", "amount": 15, "frequency": "monthly",
                                  "transaction_patterns": ["GrubHub"]}]},
    })
    monkeypatch.setattr(plaid_sync, "get_template", lambda tid: tmpl if tid == "test/card" else None)
    db_session.get(Card, linked["card_id"]).template_id = "test/card"
    db_session.commit()
    _sync(client, plaid, {"added": [_txn("t1", -10.0, "GRUBHUB CREDIT 77A")]})
    assert [r["amount"] for r in _review(client, auth_headers)] == [1000]
    assert _used(db_session, linked["benefit_id"]) == 0
    _sync(client, plaid, {"added": [_txn("t2", -3.0, "GRUBHUB CREDIT 9Z")]})
    assert _used(db_session, linked["benefit_id"]) == 300


def test_first_sync_ignores_credits_older_than_90_days(client, auth_headers, plaid, linked, db_session):
    # today is 2026-11-20: 2026-08-22 is 90 days back, 2026-08-21 one day older.
    _sync(client, plaid, {"added": [
        _txn("old", -10.0, "GRUBHUB CREDIT 1", day="2026-08-21"),
        _txn("edge", -5.0, "GRUBHUB CREDIT 2", day="2026-08-22"),
    ]})
    assert [r["amount"] for r in _review(client, auth_headers)] == [500]
    db_session.expire_all()
    row = db_session.query(PlaidTransaction).filter(PlaidTransaction.transaction_id == "old").one()
    assert row.kind == "ignored"
    # Later pulls keep sending old-dated credits to review: only the history pull is trimmed.
    _sync(client, plaid, {"added": [_txn("late", -7.0, "GRUBHUB CREDIT 3", day="2026-01-05")]})
    assert sorted(r["amount"] for r in _review(client, auth_headers)) == [500, 700]


# Value: protects=every /transactions/sync page is applied and the last cursor is saved and sent next time; fails_when=has_more is ignored, page 1's cursor is kept, or the saved cursor isn't sent; why_new=other tests use one page; seam=none; no_claim=Plaid's real paging (faked _post)
def test_sync_follows_every_page_and_resumes_from_the_last_cursor(
        client, auth_headers, plaid, linked, db_session, monkeypatch):
    sent = []
    fake = plaid_service._post

    def recording(path, body):
        if path == "/transactions/sync":
            sent.append(body.get("cursor"))
        return fake(path, body)

    monkeypatch.setattr(plaid_service, "_post", recording)
    _sync(client, plaid,
          {"added": [_txn("t1", -10.0, "STORE REFUND")], "has_more": True, "next_cursor": "c-1"},
          {"added": [_txn("t2", -20.0, "OTHER REFUND")], "next_cursor": "c-2"})
    assert sorted(r["amount"] for r in _review(client, auth_headers)) == [1000, 2000]
    db_session.expire_all()
    assert db_session.get(PlaidItem, linked["item_id"]).transactions_cursor == "c-2"
    _sync(client, plaid)
    assert sent == [None, "c-1", "c-2"]


# Value: protects=a connection whose token can't be decrypted fails alone and the next bank still syncs; fails_when=VaultDecryptionError escapes sync_all (cron 500, later banks skipped) or isn't rolled back; why_new=only PlaidError paths were tested; seam=none; no_claim=real key loss (ciphertext corrupted in the DB)
def test_undecryptable_connection_fails_alone(client, auth_headers, plaid, linked, db_session):
    pid = db_session.get(Card, linked["card_id"]).profile_id
    r = client.post("/api/plaid/exchange", headers=auth_headers, json={
        "profile_id": pid, "public_token": "pub-2", "institution_name": "Amex"})
    assert r.status_code == 201, r.text
    item = db_session.get(PlaidItem, linked["item_id"])
    item.access_token_enc = b"not-a-valid-ciphertext-" + secrets.token_bytes(16)
    db_session.commit()
    assert _sync(client, plaid) == {"synced": 1, "login_required": 0, "failed": 1}
    db_session.expire_all()
    assert db_session.get(PlaidItem, linked["item_id"]).status == "ok"
    assert db_session.get(PlaidItem, r.json()["item"]["id"]).last_synced_at is not None


# Value: protects=a removal Plaid sends twice takes the credit back once; fails_when=the reversed_at guard is dropped and the second removal eats another credit's usage; why_new=removal tests send it once; seam=none; no_claim=none beyond protects
def test_removing_a_credit_twice_takes_it_back_once(client, auth_headers, plaid, linked, db_session):
    _assigned_credit(client, auth_headers, plaid, linked)  # t1: $10 applied, rule learned
    _sync(client, plaid, {"added": [_txn("t2", -5.0, "GRUBHUB CREDIT", day="2026-11-11")]})
    assert _used(db_session, linked["benefit_id"]) == 1500
    _sync(client, plaid, {"removed": [{"transaction_id": "t1"}]})
    _sync(client, plaid, {"removed": [{"transaction_id": "t1"}]})
    assert _used(db_session, linked["benefit_id"]) == 500


# Value: protects=one bank's unexpected error (bad row, concurrent-run IntegrityError) fails that bank only; fails_when=sync_all lets a non-Plaid exception escape (cron 500, later banks skipped); why_new=only PlaidError and VaultDecryptionError were caught; seam=none; no_claim=real concurrent cron runs
def test_unexpected_error_fails_one_bank_only(client, auth_headers, plaid, linked, db_session):
    pid = db_session.get(Card, linked["card_id"]).profile_id
    r = client.post("/api/plaid/exchange", headers=auth_headers, json={
        "profile_id": pid, "public_token": "pub-2", "institution_name": "Amex"})
    assert r.status_code == 201, r.text
    bad = _txn("t1", -10.0, "STORE REFUND", day="not-a-date")
    assert _sync(client, plaid, {"added": [bad]}) == {"synced": 1, "login_required": 0, "failed": 1}
    db_session.expire_all()
    assert db_session.get(PlaidItem, linked["item_id"]).transactions_cursor is None


# Value: protects=a learned rule whose benefit was retired no longer swallows credits; fails_when=the rule still matches and the credit is recorded with 0 applied, never reaching review; why_new=rules were only tested on live benefits; seam=none; no_claim=template fallthrough after the retired rule
def test_rule_for_a_retired_benefit_sends_the_credit_to_review(client, auth_headers, plaid, linked, db_session):
    _assigned_credit(client, auth_headers, plaid, linked)  # t1 assigned, rule "grubhub credit" learned
    db_session.get(CardBenefit, linked["benefit_id"]).retired = True
    db_session.commit()
    _sync(client, plaid, {"added": [_txn("t2", -5.0, "GRUBHUB CREDIT", day="2026-11-11")]})
    assert [r["amount"] for r in _review(client, auth_headers)] == [500]


# Value: protects=a credit the owner dismissed stays dismissed when Plaid modifies it; fails_when=the re-added row goes back to 'review'; why_new=modified was only tested on applied credits; seam=none; no_claim=none beyond protects
def test_modified_dismissed_credit_stays_dismissed(client, auth_headers, plaid, linked):
    _sync(client, plaid, {"added": [_txn("t1", -25.0, "STORE REFUND")]})
    [row] = _review(client, auth_headers)
    assert client.post(f"/api/plaid/review/{row['id']}/dismiss", headers=auth_headers).status_code == 204
    _sync(client, plaid, {"modified": [_txn("t1", -30.0, "STORE REFUND")]})
    assert _review(client, auth_headers) == []


# Value: protects=a credit the owner assigned by hand stays applied when Plaid modifies it; fails_when=the re-add runs the "credit"-word gate and sends it back to review with usage undone; why_new=pass-3 red team found this regression; seam=none; no_claim=real Plaid modified payloads
def test_modified_assigned_credit_stays_applied(client, auth_headers, plaid, linked, db_session):
    _sync(client, plaid, {"added": [_txn("t1", -5.0, "STORE REFUND")]})
    [row] = _review(client, auth_headers)
    r = client.post(f"/api/plaid/review/{row['id']}/assign", headers=auth_headers,
                    json={"benefit_id": linked["benefit_id"]})
    assert r.status_code == 204
    _sync(client, plaid, {"modified": [_txn("t1", -7.0, "STORE REFUND")]})
    assert _review(client, auth_headers) == []
    db_session.expire_all()
    assert _used(db_session, linked["benefit_id"]) == 700


# Value: protects=template patterns are normalized like statement names and an empty one matches nothing; fails_when=patterns are compared raw ('uber*eats' never matches) or '' matches every credit; why_new=the one pattern test used a plain word; seam=get_template patched; no_claim=real community templates
def test_template_patterns_are_normalized_and_empty_ones_ignored(
        client, auth_headers, plaid, linked, db_session, monkeypatch):
    from app.schemas.template import CardTemplateOut
    tmpl = CardTemplateOut.model_validate({
        "id": "test/card", "name": "Test Card", "issuer": "Chase",
        "benefits": {"credits": [{"name": "Dining credit", "amount": 15, "frequency": "monthly",
                                  "transaction_patterns": ["", "Uber*Eats"]}]},
    })
    monkeypatch.setattr(plaid_sync, "get_template", lambda tid: tmpl if tid == "test/card" else None)
    db_session.get(Card, linked["card_id"]).template_id = "test/card"
    db_session.commit()
    _past_first_sync(db_session, linked["item_id"])
    _sync(client, plaid, {"added": [_txn("t1", -10.0, "UBER EATS CREDIT 1X2"), _txn("t2", -3.0, "STORE REFUND")]})
    assert [r["amount"] for r in _review(client, auth_headers)] == [300]
    assert _used(db_session, linked["benefit_id"]) == 1000


# Value: protects=matching reads the raw statement line, so a fee whose merchant_name is the issuer is still a fee; fails_when=merchant_name wins and 'american express' hides 'annual fee'; why_new=every fixture set merchant_name=None; seam=none; no_claim=Plaid's real enrichment
def test_fee_is_found_by_the_statement_line_not_merchant_name(client, auth_headers, plaid, linked, db_session):
    fee = {**_txn("f1", 95.0, "ANNUAL MEMBERSHIP FEE"), "merchant_name": "American Express"}
    _sync(client, plaid, {"added": [fee]})
    db_session.expire_all()
    row = db_session.query(PlaidTransaction).filter_by(transaction_id="f1").one()
    assert row.kind == "annual_fee"


# Value: protects=a plain merchant refund that matches a learned rule goes to review instead of eating the benefit; fails_when=rule matching runs on names without 'credit'; why_new=owner choice on outside-voice p2#4.1; seam=none; no_claim=issuers whose statement credits lack the word 'credit'
def test_refund_matching_a_rule_without_credit_goes_to_review(client, auth_headers, plaid, linked, db_session):
    _sync(client, plaid, {"added": [_txn("t1", -10.0, "GRUBHUB 8XK2")]})
    [row] = _review(client, auth_headers)
    assert client.post(f"/api/plaid/review/{row['id']}/assign", headers=auth_headers,
                       json={"benefit_id": linked["benefit_id"]}).status_code == 204
    _sync(client, plaid, {"added": [_txn("t2", -4.0, "GRUBHUB 9QQ1", day="2026-11-12")]})
    assert [r["amount"] for r in _review(client, auth_headers)] == [400]
    assert _used(db_session, linked["benefit_id"]) == 1000


@pytest.fixture
def blank(client, auth_headers, plaid):
    """A connected bank whose one account was imported with the open date left blank."""
    pid = client.post("/api/profiles", json={"name": "George"}, headers=auth_headers).json()["id"]
    item_id = client.post("/api/plaid/exchange", headers=auth_headers, json={
        "profile_id": pid, "public_token": "pub-1", "institution_name": "Chase"}).json()["item"]["id"]
    r = client.post(f"/api/plaid/items/{item_id}/import", headers=auth_headers, json={
        "accounts": [{"account_id": "acc-1", "action": "create"}]})
    assert r.status_code == 200, r.text
    return {"card_id": r.json()[0]["card_id"], "item_id": item_id}


def _card(client, headers, card_id):
    return client.get(f"/api/cards/{card_id}", headers=headers).json()


def test_sync_estimates_a_blank_open_date_once_history_is_complete(client, auth_headers, plaid, blank, db_session):
    plaid["txn_dates"] = {"acc-1": ["2026-11-10", "2025-06-01", "2025-03-10"], "acc-chk": ["2024-01-02"]}
    # Plaid still loading history: no estimate yet, and the pull still counts as history.
    _sync(client, plaid, {"transactions_update_status": "INITIAL_UPDATE_COMPLETE"})
    assert _card(client, auth_headers, blank["card_id"])["open_date"] is None
    assert db_session.get(PlaidItem, blank["item_id"]).history_complete_at is None

    _sync(client, plaid, {"transactions_update_status": "HISTORICAL_UPDATE_COMPLETE"})
    card = _card(client, auth_headers, blank["card_id"])
    assert (card["open_date"], card["open_date_estimated"]) == ("2025-03-10", True)
    # A guess builds no fee schedule.
    assert card["annual_fee_date"] is None
    assert not any(e["event_type"] == "annual_fee_posted" for e in card["events"])

    # An edit that leaves open_date out keeps the flag.
    r = client.put(f"/api/cards/{blank['card_id']}", headers=auth_headers, json={"custom_notes": "metal"})
    assert r.status_code == 200 and r.json()["open_date_estimated"] is True

    # The owner clears it: later syncs leave it clear.
    r = client.put(f"/api/cards/{blank['card_id']}", headers=auth_headers, json={"open_date": None})
    assert r.status_code == 200 and r.json()["open_date_estimated"] is False
    _sync(client, plaid, {"transactions_update_status": "HISTORICAL_UPDATE_COMPLETE"})
    assert _card(client, auth_headers, blank["card_id"])["open_date"] is None


def test_history_credits_arriving_late_still_go_to_review(client, auth_headers, plaid, linked, db_session, monkeypatch):
    # Day one brings only recent weeks; the older history arrives on a later sync.
    tmpl = type("T", (), {"transaction_patterns": {"Dining credit": ["grubhub credit"]}})()
    monkeypatch.setattr(plaid_sync, "get_template", lambda tid: tmpl if tid == "test/card" else None)
    db_session.get(Card, linked["card_id"]).template_id = "test/card"
    db_session.commit()
    _sync(client, plaid, {"transactions_update_status": "INITIAL_UPDATE_COMPLETE"})
    _sync(client, plaid, {"transactions_update_status": "HISTORICAL_UPDATE_COMPLETE", "added": [
        _txn("h1", -15.0, "GRUBHUB CREDIT", day="2026-11-01"),
        _txn("h2", -15.0, "GRUBHUB CREDIT", day="2025-06-01"),
    ]})
    assert _used(db_session, linked["benefit_id"]) == 0  # not auto-applied
    assert [r["amount"] for r in _review(client, auth_headers)] == [1500]  # the old one is ignored


def test_sync_skips_an_estimate_at_the_edge_of_history(client, auth_headers, plaid, blank, db_session):
    # today 2026-11-20; 730 days back is 2024-11-20. A first transaction within
    # 30 days of that means the card is older than the history Plaid shares.
    plaid["txn_dates"] = {"acc-1": ["2026-11-10", "2024-12-15"]}
    _sync(client, plaid, {"transactions_update_status": "HISTORICAL_UPDATE_COMPLETE"})
    assert _card(client, auth_headers, blank["card_id"])["open_date"] is None


def test_sync_skips_an_estimate_when_the_bank_shares_less_history(client, auth_headers, plaid, blank):
    # The bank shared only about a year across all accounts: a card whose first
    # transaction is at that start is older than the history.
    plaid["txn_dates"] = {"acc-1": ["2026-11-10", "2025-11-25"], "acc-chk": ["2025-11-21"]}
    _sync(client, plaid, {"transactions_update_status": "HISTORICAL_UPDATE_COMPLETE"})
    assert _card(client, auth_headers, blank["card_id"])["open_date"] is None


def test_sync_estimate_retries_after_a_plaid_error(client, auth_headers, plaid, blank, db_session):
    plaid["txn_dates"] = {"acc-1": ["2026-11-10", "2025-03-10"], "acc-chk": ["2023-05-01"]}
    plaid["txn_error"] = "INTERNAL_SERVER_ERROR"
    assert _sync(client, plaid, {"transactions_update_status": "HISTORICAL_UPDATE_COMPLETE"})["synced"] == 1
    assert _card(client, auth_headers, blank["card_id"])["open_date"] is None
    db_session.expire_all()
    assert db_session.get(PlaidItem, blank["item_id"]).history_complete_at is None  # tried again tomorrow

    plaid["txn_error"] = None
    _sync(client, plaid, {"transactions_update_status": "HISTORICAL_UPDATE_COMPLETE"})
    assert _card(client, auth_headers, blank["card_id"])["open_date"] == "2025-03-10"
    db_session.expire_all()
    assert db_session.get(PlaidItem, blank["item_id"]).history_complete_at is not None


def test_sync_leaves_the_card_with_the_banks_oldest_transaction_blank(client, auth_headers, plaid, blank):
    # A one-card bank, or a bank that cut its history at this card's first line:
    # the two look the same, so no estimate (a wrong one would count toward 5/24).
    plaid["txn_dates"] = {"acc-1": ["2026-11-10", "2026-08-03"]}
    _sync(client, plaid, {"transactions_update_status": "HISTORICAL_UPDATE_COMPLETE"})
    card = _card(client, auth_headers, blank["card_id"])
    assert (card["open_date"], card["open_date_estimated"]) == (None, False)


def test_import_after_history_is_complete_estimates_right_away(client, auth_headers, plaid, blank, db_session):
    item = db_session.get(PlaidItem, blank["item_id"])
    item.history_complete_at = item.created_at
    db_session.commit()
    client.delete(f"/api/cards/{blank['card_id']}", headers=auth_headers)
    plaid["txn_dates"] = {"acc-1": ["2026-11-10", "2025-03-10"], "acc-chk": ["2023-05-01"]}
    r = client.post(f"/api/plaid/items/{blank['item_id']}/import", headers=auth_headers, json={
        "accounts": [{"account_id": "acc-1", "action": "create"}]})
    assert r.status_code == 200, r.text
    card = _card(client, auth_headers, r.json()[0]["card_id"])
    assert (card["open_date"], card["open_date_estimated"]) == ("2025-03-10", True)


def test_import_on_an_old_connection_needs_an_open_date(client, auth_headers, plaid, blank, db_session):
    db_session.get(PlaidItem, blank["item_id"]).history_days = None
    db_session.commit()
    client.delete(f"/api/cards/{blank['card_id']}", headers=auth_headers)
    r = client.post(f"/api/plaid/items/{blank['item_id']}/import", headers=auth_headers, json={
        "accounts": [{"account_id": "acc-1", "action": "create"}]})
    assert r.status_code == 400 and "Open date is required" in r.json()["detail"]


def test_confirming_an_estimate_builds_the_fee_schedule(client, auth_headers, plaid, blank, db_session):
    client.put(f"/api/cards/{blank['card_id']}", headers=auth_headers, json={"annual_fee": 95})
    plaid["txn_dates"] = {"acc-1": ["2026-11-10", "2025-03-10"], "acc-chk": ["2023-05-01"]}
    _sync(client, plaid, {"transactions_update_status": "HISTORICAL_UPDATE_COMPLETE"})
    card = _card(client, auth_headers, blank["card_id"])
    assert card["open_date_estimated"] is True and card["annual_fee_date"] is None

    # The owner corrects the guess: the schedule follows the real date.
    r = client.put(f"/api/cards/{blank['card_id']}", headers=auth_headers, json={"open_date": "2024-01-15"})
    assert r.status_code == 200, r.text
    card = _card(client, auth_headers, blank["card_id"])
    assert card["open_date_estimated"] is False
    # Anniversaries come from 2024-01-15, not the guessed 2025-03-10.
    fees = sorted(e["event_date"] for e in card["events"] if e["event_type"] == "annual_fee_posted")
    assert fees[0] == "2024-01-15" and all(d.endswith("-15") for d in fees)
    assert card["annual_fee_date"].startswith("2027-") and card["annual_fee_date"].endswith("-15")


def test_sync_logs_history_status_until_history_is_complete(client, plaid, linked, caplog):
    # Diagnoses connections stuck in history mode; warning so the hosted log keeps it.
    with caplog.at_level(logging.WARNING, logger="app.services.plaid_sync"):
        _sync(client, plaid, {"transactions_update_status": "INITIAL_UPDATE_COMPLETE"})
        assert f"Plaid history for item {linked['item_id']}: status=INITIAL_UPDATE_COMPLETE" in caplog.text
        _sync(client, plaid, {"transactions_update_status": "HISTORICAL_UPDATE_COMPLETE"})
        caplog.clear()
        _sync(client, plaid, {"transactions_update_status": "HISTORICAL_UPDATE_COMPLETE"})
    assert "Plaid history" not in caplog.text  # quiet once complete
