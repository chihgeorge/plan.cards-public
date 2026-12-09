"""Year-to-date credit totals survive a period reset (benefit_usage_periods)."""
from datetime import date

import pytest

from app.models.card_benefit import CardBenefit

TODAY = date(2026, 12, 8)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr("app.services.benefit_service.get_today", lambda db, user_id=None: TODAY)


def _monthly(client, auth_headers):
    profile = client.post("/api/profiles", json={"name": "History"}, headers=auth_headers).json()
    card = client.post("/api/cards", json={
        "profile_id": profile["id"], "card_name": "Test Card", "issuer": "Test", "open_date": "2024-01-15",
    }, headers=auth_headers).json()
    benefit = client.post(f"/api/cards/{card['id']}/benefits", json={
        "benefit_name": "Dining Credit", "benefit_amount": 1000, "frequency": "monthly",
    }, headers=auth_headers).json()
    return card["id"], benefit["id"]


def _set_stored_period(db_session, benefit_id, start, used):
    b = db_session.get(CardBenefit, benefit_id)
    b.period_start = start
    b.amount_used = used
    db_session.commit()


def _read(client, auth_headers, card_id):
    return client.get(f"/api/cards/{card_id}/benefits", headers=auth_headers).json()[0]


def test_rollover_keeps_the_ended_period_in_the_year_total(client, auth_headers, db_session):
    card_id, benefit_id = _monthly(client, auth_headers)
    _set_stored_period(db_session, benefit_id, date(2026, 11, 1), 800)

    b = _read(client, auth_headers, card_id)
    assert b["amount_used"] == 0
    assert b["used_this_year"] == 800

    client.put(f"/api/cards/{card_id}/benefits/{benefit_id}/usage", json={"amount_used": 300}, headers=auth_headers)
    assert _read(client, auth_headers, card_id)["used_this_year"] == 1100


def test_last_years_period_is_not_counted(client, auth_headers, db_session):
    card_id, benefit_id = _monthly(client, auth_headers)
    _set_stored_period(db_session, benefit_id, date(2025, 12, 1), 500)
    assert _read(client, auth_headers, card_id)["used_this_year"] == 0


def test_history_endpoint_records_earlier_usage_and_overwrites(client, auth_headers):
    card_id, benefit_id = _monthly(client, auth_headers)
    url = f"/api/cards/{card_id}/benefits/{benefit_id}/history"
    r = client.put(url, json={"period_start": "2026-01-01", "amount_used": 9000}, headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["used_this_year"] == 9000

    client.put(url, json={"period_start": "2026-01-01", "amount_used": 7000}, headers=auth_headers)
    client.put(f"/api/cards/{card_id}/benefits/{benefit_id}/usage", json={"amount_used": 200}, headers=auth_headers)
    assert _read(client, auth_headers, card_id)["used_this_year"] == 7200


def test_benefit_lists_its_ended_periods_newest_first(client, auth_headers):
    card_id, benefit_id = _monthly(client, auth_headers)
    url = f"/api/cards/{card_id}/benefits/{benefit_id}/history"
    client.put(url, json={"period_start": "2026-02-01", "amount_used": 300}, headers=auth_headers)
    client.put(url, json={"period_start": "2026-11-01", "amount_used": 1000}, headers=auth_headers)
    assert _read(client, auth_headers, card_id)["usage_history"] == [
        {"period_start": "2026-11-01", "amount_used": 1000},
        {"period_start": "2026-02-01", "amount_used": 300},
    ]


# Value: protects=a mid-period date entered in the card page's "earlier period" row lands on that period's start;
#   fails_when=the history route stores the raw date, so Nov 15 and Nov 1 become two rows and the year total counts both;
#   why_new=the card page now exposes a free date input to /history; seam=none; no_claim=cardiversary alignment
def test_history_endpoint_snaps_a_mid_period_date_to_its_period_start(client, auth_headers):
    card_id, benefit_id = _monthly(client, auth_headers)
    url = f"/api/cards/{card_id}/benefits/{benefit_id}/history"
    client.put(url, json={"period_start": "2026-11-01", "amount_used": 300}, headers=auth_headers)
    r = client.put(url, json={"period_start": "2026-11-15", "amount_used": 500}, headers=auth_headers)
    assert r.json()["usage_history"] == [{"period_start": "2026-11-01", "amount_used": 500}]
    assert r.json()["used_this_year"] == 500
    late = client.put(url, json={"period_start": "2026-12-05", "amount_used": 100}, headers=auth_headers)
    assert late.status_code == 400


# Value: protects=a history row saved under an older frequency (even one sharing the current start) is edited in place;
#   fails_when=the edit is snapped to the new anchor, so it 400s or overwrites a different period's row;
#   why_new=adversarial + outside-voice finding on the snap; seam=none; no_claim=open-date changes (same lookup)
def test_history_endpoint_edits_a_row_saved_under_an_older_frequency(client, auth_headers, monkeypatch):
    card_id, benefit_id = _monthly(client, auth_headers)
    monkeypatch.setattr("app.services.benefit_service.get_today", lambda db, user_id=None: date(2026, 10, 10))
    client.put(f"/api/cards/{card_id}/benefits/{benefit_id}/usage", json={"amount_used": 400}, headers=auth_headers)
    client.put(f"/api/cards/{card_id}/benefits/{benefit_id}", json={"frequency": "quarterly"}, headers=auth_headers)
    url = f"/api/cards/{card_id}/benefits/{benefit_id}/history"
    r = client.put(url, json={"period_start": "2026-10-01", "amount_used": 250}, headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["usage_history"] == [{"period_start": "2026-10-01", "amount_used": 250}]


# Value: protects=a mistyped date before the card opened is refused instead of overwriting the first cardiversary period;
#   fails_when=the snap maps it to open_date; why_new=adversarial finding; seam=none; no_claim=calendar resets
def test_history_endpoint_refuses_a_cardiversary_date_before_the_open_date(client, auth_headers):
    card_id, benefit_id = _monthly(client, auth_headers)
    client.put(f"/api/cards/{card_id}/benefits/{benefit_id}", json={"reset_type": "cardiversary"}, headers=auth_headers)
    r = client.put(
        f"/api/cards/{card_id}/benefits/{benefit_id}/history",
        json={"period_start": "2023-06-01", "amount_used": 100}, headers=auth_headers,
    )
    assert r.status_code == 400


# Value: protects=a retired benefit's frozen stored period cannot get a second history row; fails_when=the retired check is
#   dropped, so _used_this_year counts the same cents twice; why_new=pass-2 testing finding; seam=none; no_claim=none
def test_history_endpoint_refuses_a_retired_benefits_stored_period(client, auth_headers, db_session):
    card_id, benefit_id = _monthly(client, auth_headers)
    b = db_session.get(CardBenefit, benefit_id)
    b.period_start, b.amount_used, b.retired = date(2026, 6, 1), 500, True
    db_session.commit()
    r = client.put(
        f"/api/cards/{card_id}/benefits/{benefit_id}/history",
        json={"period_start": "2026-06-15", "amount_used": 100}, headers=auth_headers,
    )
    assert r.status_code == 400


def test_history_endpoint_refuses_the_current_period(client, auth_headers):
    card_id, benefit_id = _monthly(client, auth_headers)
    r = client.put(
        f"/api/cards/{card_id}/benefits/{benefit_id}/history",
        json={"period_start": "2026-12-01", "amount_used": 100}, headers=auth_headers,
    )
    assert r.status_code == 400


def test_frequency_change_keeps_the_old_periods_usage(client, auth_headers, db_session):
    card_id, benefit_id = _monthly(client, auth_headers)
    client.put(f"/api/cards/{card_id}/benefits/{benefit_id}/usage", json={"amount_used": 400}, headers=auth_headers)
    r = client.put(f"/api/cards/{card_id}/benefits/{benefit_id}", json={"frequency": "annual"}, headers=auth_headers)
    assert r.json()["amount_used"] == 0
    # The December period (started this year) still counts.
    assert r.json()["used_this_year"] == 400


# Value: protects=deleting a benefit removes its usage history rows; fails_when=cascade/ondelete dropped so orphan rows remain or delete fails on FK; why_new=no delete test touches benefit_usage_periods; seam=none; no_claim=card soft delete
def test_deleting_a_benefit_removes_its_history(client, auth_headers, db_session):
    from app.models.card_benefit import BenefitUsagePeriod
    card_id, benefit_id = _monthly(client, auth_headers)
    client.put(f"/api/cards/{card_id}/benefits/{benefit_id}/history",
               json={"period_start": "2026-01-01", "amount_used": 500}, headers=auth_headers)
    r = client.delete(f"/api/cards/{card_id}/benefits/{benefit_id}", headers=auth_headers)
    assert r.status_code in (200, 204)
    db_session.expire_all()
    assert db_session.query(BenefitUsagePeriod).filter_by(benefit_id=benefit_id).count() == 0


# Value: protects=a template frequency change saves the old period's usage before reset; fails_when=_save_period call removed from template_sync so the year total loses it; why_new=only the API frequency path was tested; seam=none; no_claim=full sync_cards_to_templates matching
def test_template_frequency_change_keeps_the_old_periods_usage(client, auth_headers, db_session):
    from app.services.template_sync import _apply_template_entry
    card_id, benefit_id = _monthly(client, auth_headers)
    _set_stored_period(db_session, benefit_id, date(2026, 12, 1), 600)
    b = db_session.get(CardBenefit, benefit_id)
    assert _apply_template_entry(b, name=b.benefit_name, amount=b.benefit_amount,
                                 frequency="annual", reset_type=b.reset_type, key=b.template_key)
    db_session.commit()
    assert _read(client, auth_headers, card_id)["used_this_year"] == 600


# Value: protects=history edits never touch another profile's card; fails_when=route drops _get_card/_get_benefit pairing and accepts a benefit from another card; why_new=new route; seam=none; no_claim=multi-user ownership (shared _get_card)
def test_history_endpoint_rejects_a_benefit_from_another_card(client, auth_headers):
    card_id, benefit_id = _monthly(client, auth_headers)
    profile_id = client.get(f"/api/cards/{card_id}", headers=auth_headers).json()["profile_id"]
    other_card = client.post("/api/cards", json={
        "profile_id": profile_id, "card_name": "Other", "issuer": "Test", "open_date": "2024-01-15",
    }, headers=auth_headers).json()["id"]
    r = client.put(f"/api/cards/{other_card}/benefits/{benefit_id}/history",
                   json={"period_start": "2026-01-01", "amount_used": 100}, headers=auth_headers)
    assert r.status_code == 404


# Value: protects=an ended period with nothing used writes no history row; fails_when=_save_period drops its amount_used guard and stores zero rows on every rollover; why_new=rollover tests only used nonzero usage; seam=none; no_claim=the history endpoint's own zero handling
def test_rollover_with_zero_usage_writes_no_history_row(client, auth_headers, db_session):
    from app.models.card_benefit import BenefitUsagePeriod
    card_id, benefit_id = _monthly(client, auth_headers)
    _set_stored_period(db_session, benefit_id, date(2026, 11, 1), 0)
    assert _read(client, auth_headers, card_id)["used_this_year"] == 0
    db_session.expire_all()
    assert db_session.query(BenefitUsagePeriod).filter_by(benefit_id=benefit_id).count() == 0


# Value: protects=a second request that rolls the same period over at once gets a 200, not a unique-key 500; fails_when=_retry_rollover_race removed from the list paths; why_new=race found in review, reproduced in QA; seam=none; no_claim=Postgres lock timing
def test_concurrent_rollover_retries_instead_of_failing(client, auth_headers, db_session):
    from app.models.card_benefit import BenefitUsagePeriod
    from app.services.benefit_service import list_all_benefits
    card_id, benefit_id = _monthly(client, auth_headers)
    _set_stored_period(db_session, benefit_id, date(2026, 11, 1), 800)
    held = db_session.get(CardBenefit, benefit_id)
    assert held.usage_periods == []  # this "request" read the row before the other one rolled it over
    _read(client, auth_headers, card_id)  # the other request rolls over and saves history
    out = list_all_benefits(db_session)
    assert out[0].used_this_year == 800
    db_session.expire_all()
    assert db_session.query(BenefitUsagePeriod).filter_by(benefit_id=benefit_id).count() == 1


# Value: protects=a frequency change whose new period starts the same day keeps the old usage, and the next rollover adds to it; fails_when=_used_this_year skips the same-start row again or _save_period overwrites it; why_new=red-team finding; seam=none; no_claim=template sync path (same helper)
def test_frequency_change_on_the_same_start_day_keeps_and_adds(client, auth_headers, db_session, monkeypatch):
    card_id, benefit_id = _monthly(client, auth_headers)
    jan = date(2026, 1, 10)
    monkeypatch.setattr("app.services.benefit_service.get_today", lambda db, user_id=None: jan)
    client.put(f"/api/cards/{card_id}/benefits/{benefit_id}/usage", json={"amount_used": 400}, headers=auth_headers)
    r = client.put(f"/api/cards/{card_id}/benefits/{benefit_id}", json={"frequency": "quarterly"}, headers=auth_headers)
    assert r.json()["used_this_year"] == 400  # Jan 1 monthly row counts beside the Jan 1 quarter
    client.put(f"/api/cards/{card_id}/benefits/{benefit_id}/usage", json={"amount_used": 300}, headers=auth_headers)
    monkeypatch.setattr("app.services.benefit_service.get_today", lambda db, user_id=None: date(2026, 4, 2))
    assert _read(client, auth_headers, card_id)["used_this_year"] == 700


# Value: protects=include_inactive adds closed cards' credits to the year total and the default list still hides them; fails_when=the flag is ignored or the default filter is dropped; why_new=new query parameter; seam=none; no_claim=retired benefits (same filter line)
def test_include_inactive_lists_closed_cards(client, auth_headers, db_session):
    card_id, benefit_id = _monthly(client, auth_headers)
    client.put(f"/api/cards/{card_id}/benefits/{benefit_id}/usage", json={"amount_used": 500}, headers=auth_headers)
    from app.models.card import Card
    db_session.get(Card, card_id).status = "closed"
    db_session.commit()
    assert client.get("/api/benefits", headers=auth_headers).json() == []
    items = client.get("/api/benefits?include_inactive=true", headers=auth_headers).json()
    assert [b["used_this_year"] for b in items] == [500]


# Value: protects=a benefit retired in an earlier year adds nothing to this year's total; fails_when=_used_this_year uses today's period instead of the stored start; why_new=include_inactive now lists retired benefits; seam=none; no_claim=closed cards (they still roll over)
def test_benefit_retired_last_year_is_not_counted(client, auth_headers, db_session):
    card_id, benefit_id = _monthly(client, auth_headers)
    b = db_session.get(CardBenefit, benefit_id)
    b.period_start, b.amount_used, b.retired = date(2025, 6, 1), 500, True
    db_session.commit()
    items = client.get("/api/benefits?include_inactive=true", headers=auth_headers).json()
    assert [i["used_this_year"] for i in items] == [0]


# Value: protects=a usage edit that collides with another request's rollover gets a 200, not a unique-key 500; fails_when=_retry_rollover_race removed from update_usage; why_new=outside review found the writers unwrapped; seam=none; no_claim=Plaid sync paths (retried next day)
def test_usage_edit_during_concurrent_rollover_retries(client, auth_headers, db_session):
    from app.models.card import Card
    from app.schemas.card_benefit import BenefitUsageUpdate
    from app.services.benefit_service import update_usage
    card_id, benefit_id = _monthly(client, auth_headers)
    _set_stored_period(db_session, benefit_id, date(2026, 11, 1), 800)
    held = db_session.get(CardBenefit, benefit_id)
    assert held.usage_periods == []  # read before the other request rolls over
    _read(client, auth_headers, card_id)  # the other request rolls over and saves history
    out = update_usage(db_session, held, db_session.get(Card, card_id), BenefitUsageUpdate(amount_used=300))
    assert out.amount_used == 300
    assert out.used_this_year == 1100


# Value: protects=a benefit edit or history entry that collides with another request's rollover gets a 200, not a unique-key 500; fails_when=_retry_rollover_race removed from update_benefit or set_usage_history; why_new=only update_usage's wrapper was tested; seam=none; no_claim=Postgres lock timing
@pytest.mark.parametrize("writer", ["update_benefit", "set_usage_history"])
def test_other_writers_retry_during_concurrent_rollover(client, auth_headers, db_session, writer):
    from app.models.card import Card
    from app.schemas.card_benefit import BenefitHistoryUpdate, CardBenefitUpdate
    from app.services import benefit_service
    card_id, benefit_id = _monthly(client, auth_headers)
    _set_stored_period(db_session, benefit_id, date(2026, 11, 1), 800)
    held = db_session.get(CardBenefit, benefit_id)
    assert held.usage_periods == []  # read before the other request rolls over
    _read(client, auth_headers, card_id)  # the other request rolls over and saves history
    data = (CardBenefitUpdate(frequency="annual") if writer == "update_benefit"
            else BenefitHistoryUpdate(period_start=date(2026, 1, 1), amount_used=200))
    out = getattr(benefit_service, writer)(db_session, held, db_session.get(Card, card_id), data)
    assert out.used_this_year == (800 if writer == "update_benefit" else 1000)


# Value: protects=a page left open past a period reset cannot write its "current" amount into the new period;
#   fails_when=/usage ignores period_start, so the open page's amount lands on the new period and the old one keeps its stale total;
#   the old client (no period_start) must still work.
def test_usage_refuses_a_period_the_page_showed_before_a_reset(client, auth_headers, db_session):
    card_id, benefit_id = _monthly(client, auth_headers)
    url = f"/api/cards/{card_id}/benefits/{benefit_id}/usage"
    _set_stored_period(db_session, benefit_id, date(2026, 11, 1), 800)
    r = client.put(url, json={"amount_used": 300, "period_start": "2026-11-01"}, headers=auth_headers)
    assert r.status_code == 409
    assert _read(client, auth_headers, card_id)["amount_used"] == 0

    assert client.put(url, json={"amount_used": 300, "period_start": "2026-12-01"}, headers=auth_headers).status_code == 200
    assert client.put(url, json={"amount_used": 400}, headers=auth_headers).json()["amount_used"] == 400


# Value: protects=a retired credit shows the period its frozen amount belongs to, and accepts no history after it;
#   fails_when=the card page shows today's period beside June's amount, or rows after retirement inflate the year total.
def test_retired_benefit_reports_its_stored_period_and_refuses_later_ones(client, auth_headers, db_session):
    card_id, benefit_id = _monthly(client, auth_headers)
    b = db_session.get(CardBenefit, benefit_id)
    b.period_start, b.amount_used, b.retired = date(2026, 6, 1), 500, True
    db_session.commit()
    out = _read(client, auth_headers, card_id)
    assert (out["period_start"], out["period_end"], out["days_until_reset"]) == ("2026-06-01", "2026-06-30", 0)

    url = f"/api/cards/{card_id}/benefits/{benefit_id}/history"
    assert client.put(url, json={"period_start": "2026-09-01", "amount_used": 100}, headers=auth_headers).status_code == 400
    assert client.put(url, json={"period_start": "2026-05-01", "amount_used": 100}, headers=auth_headers).status_code == 200


# Value: protects=the dashboard's benefits list does not grow with every ended period;
#   fails_when=GET /api/benefits carries every benefit's full history on each dashboard load.
def test_benefits_list_leaves_out_usage_history(client, auth_headers, db_session):
    card_id, benefit_id = _monthly(client, auth_headers)
    _set_stored_period(db_session, benefit_id, date(2026, 11, 1), 800)
    assert _read(client, auth_headers, card_id)["usage_history"]
    item = client.get("/api/benefits", headers=auth_headers).json()[0]
    assert item["usage_history"] == []
    assert item["used_this_year"] == 800


# Value: protects=a credit template sync retired before its first read (period_start NULL) still saves usage;
#   fails_when=/usage compares the page's period with the NULL start and answers 409 on every save.
def test_retired_benefit_without_a_stored_period_still_saves_usage(client, auth_headers, db_session):
    card_id, benefit_id = _monthly(client, auth_headers)
    b = db_session.get(CardBenefit, benefit_id)
    b.period_start, b.retired = None, True
    db_session.commit()
    shown = _read(client, auth_headers, card_id)["period_start"]
    r = client.put(f"/api/cards/{card_id}/benefits/{benefit_id}/usage",
                   json={"amount_used": 300, "period_start": shown}, headers=auth_headers)
    assert r.status_code == 200
    assert (r.json()["amount_used"], r.json()["period_start"], r.json()["used_this_year"]) == (300, shown, 300)
    assert db_session.get(CardBenefit, benefit_id).period_start.isoformat() == shown



# Value: protects=a retired credit with no stored start still refuses a period the page showed before a reset;
#   fails_when=the NULL start skips the check, so December's page saving in January lands in January's year total.
def test_retired_benefit_without_a_stored_period_refuses_an_older_shown_period(client, auth_headers, db_session):
    card_id, benefit_id = _monthly(client, auth_headers)
    b = db_session.get(CardBenefit, benefit_id)
    b.period_start, b.retired = None, True
    db_session.commit()
    r = client.put(f"/api/cards/{card_id}/benefits/{benefit_id}/usage",
                   json={"amount_used": 300, "period_start": "2026-11-01"}, headers=auth_headers)
    assert r.status_code == 409
    db_session.expire_all()
    assert db_session.get(CardBenefit, benefit_id).period_start is None


# Value: protects=a retired cardiversary credit's period end keeps the open-date anchor after a short month;
#   fails_when=the end is computed from the stored start alone (Feb 28 -> Mar 27 instead of Mar 30).
def test_retired_cardiversary_period_end_keeps_the_anchor(client, auth_headers, db_session):
    profile = client.post("/api/profiles", json={"name": "Anchor"}, headers=auth_headers).json()
    card = client.post("/api/cards", json={
        "profile_id": profile["id"], "card_name": "Anchor Card", "issuer": "Test", "open_date": "2024-01-31",
    }, headers=auth_headers).json()
    benefit = client.post(f"/api/cards/{card['id']}/benefits", json={
        "benefit_name": "Monthly", "benefit_amount": 1000, "frequency": "monthly", "reset_type": "cardiversary",
    }, headers=auth_headers).json()
    b = db_session.get(CardBenefit, benefit["id"])
    b.period_start, b.retired = date(2026, 2, 28), True
    db_session.commit()
    out = _read(client, auth_headers, card["id"])
    assert (out["period_start"], out["period_end"]) == ("2026-02-28", "2026-03-30")
