"""Annual-fee earn-back (value_service): fee years, certificates, points, verdicts.
All cards here are made up."""
from datetime import date

import pytest

from app.models.card import Card
from app.models.card_benefit import CardBenefit
from app.models.card_event import CardEvent
from app.services.template_loader import get_all_templates, get_programs

TODAY = date(2026, 12, 8)


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    for mod in ("services.benefit_service", "services.card_service", "services.value_service", "routers.certificates"):
        monkeypatch.setattr(f"app.{mod}.get_today", lambda db, user_id=None: TODAY)


_n = iter(range(10**6))


def _profile(client, h):
    return client.post("/api/profiles", json={"name": f"Value {next(_n)}"}, headers=h).json()["id"]


def _card(client, h, **fields):
    body = {"profile_id": _profile(client, h), "card_name": "Test Card", "issuer": "Test"}
    body.update(fields)
    r = client.post("/api/cards", json=body, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _value(client, h, card_id, back=0):
    r = client.get(f"/api/cards/{card_id}/value?back={back}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_programs_file_loads_and_is_not_a_template():
    assert get_programs()["programs"]["hyatt"]["cpp_low"] == 1.4
    assert get_programs()["reviewed"] == "2026-12"
    assert not any(t.id.startswith("_programs") for t in get_all_templates())


def test_no_fee_posted_yet_has_no_value(client, auth_headers):
    card_id = _card(client, auth_headers, open_date="2026-06-01")
    assert _value(client, auth_headers, card_id) is None


def test_anniversary_certificate_counts_once_issued_until_it_expires(client, auth_headers, db_session):
    # Opened 2024-03-10: fees post at opening, 2025-04-10 and 2026-04-10.
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    v = _value(client, auth_headers, card_id)
    assert v["window_start"] == "2026-04-10" and v["window_end"] == "2027-04-10"
    assert v["fee_cents"] == 9500
    [cert] = v["in_hand"]
    assert v["expired_unused"] == []
    # Chase posts the free night about eight weeks after the fee (issue_delay_days: 56).
    assert cert["value_cents"] == 24000 and cert["issued_on"] == "2026-06-05" and cert["expires_on"] == "2027-06-05"
    # Unused but not expired: it counts at its published value.
    assert v["certificates_cents"] == 24000 and v["verdict"] == "earned"
    assert [c["id"] for c in v["redeemed"]] == [cert["id"]]

    # Expired unused: it stops counting.
    from app.models.card_certificate import CardCertificate
    db_session.get(CardCertificate, cert["id"]).expires_on = date(2026, 12, 1)
    db_session.commit()
    v = _value(client, auth_headers, card_id)
    assert v["certificates_cents"] == 0 and v["verdict"] == "short" and v["short_by_cents"] == 9500
    # It moves from "in hand" to "expired unused".
    assert v["in_hand"] == [] and [c["id"] for c in v["expired_unused"]] == [cert["id"]]
    db_session.get(CardCertificate, cert["id"]).expires_on = date(2027, 6, 5)
    db_session.commit()

    r = client.put(f"/api/cards/{card_id}/certificates/{cert['id']}",
                   json={"redeemed_on": "2026-11-01"}, headers=auth_headers)
    assert r.status_code == 200
    v = _value(client, auth_headers, card_id)
    assert v["certificates_cents"] == 24000 and v["verdict"] == "earned" and v["in_hand"] == []
    assert v["expired_unused"] == []  # redeemed, so not lost

    # The owner's actual price replaces the published value.
    client.put(f"/api/cards/{card_id}/certificates/{cert['id']}", json={"redeemed_value_cents": 31000}, headers=auth_headers)
    assert _value(client, auth_headers, card_id)["certificates_cents"] == 31000

    # Unmarking drops the price too, and reading again creates no duplicate.
    client.put(f"/api/cards/{card_id}/certificates/{cert['id']}", json={"redeemed_on": None}, headers=auth_headers)
    certs = client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()
    assert len(certs) == 1 and certs[0]["redeemed_value_cents"] is None


def test_points_count_at_low_cpp_for_the_verdict(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, template_id="capitalone/venture_x", annual_fee=395, open_date="2024-03-10")
    b = db_session.query(CardBenefit).filter_by(card_id=card_id, benefit_type="credit").first()
    b.amount_used = 30000  # cardiversary travel credit, period started 2026-03-10
    db_session.commit()
    v = _value(client, auth_headers, card_id)
    # The credit period 2026-03-10..2027-03-09 straddles the 2026-04-10 fee, so it counts in both fee years.
    assert v["credits_cents"] == 30000
    [p] = v["points_items"]
    assert (p["points"], p["low_cents"], p["high_cents"]) == (10000, 14500, 18500)
    assert v["verdict"] == "earned_with_points"  # 30000 + 14500 >= 39500
    prev = _value(client, auth_headers, card_id, back=1)
    assert prev["credits_cents"] == 30000 and prev["window_end"] == "2026-04-10"


# Value: protects=a card with one cardiversary credit keeps fee years, where a calendar-year credit used after a May
# fee counts toward that fee year; fails_when=only periods starting inside the fee year count (the Jan 1 period was
# dropped), or the card switched to calendar years; why_new=earn-back showed 0 for cards renewed mid-year;
# seam=none; no_claim=which fee year the usage really happened in
def test_credit_period_straddling_the_fee_date_counts(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, card_name="Mixed Card", open_date="2024-04-20", annual_fee=250)
    client.post(f"/api/cards/{card_id}/benefits", json={
        "benefit_name": "Airline", "benefit_amount": 20000, "frequency": "annual"}, headers=auth_headers)
    client.post(f"/api/cards/{card_id}/benefits", json={
        "benefit_name": "Travel", "benefit_amount": 5000, "frequency": "annual",
        "reset_type": "cardiversary"}, headers=auth_headers)
    b = db_session.query(CardBenefit).filter_by(card_id=card_id, benefit_name="Airline").first()
    b.amount_used = 20000
    db_session.commit()
    v = _value(client, auth_headers, card_id)
    assert v["basis"] == "fee_year"
    assert v["window_start"] == "2026-05-20" and v["credits_cents"] == 20000
    assert _value(client, auth_headers, card_id, back=1)["credits_cents"] == 20000  # 2025-05-20..2026-05-20 overlaps too
    assert _value(client, auth_headers, card_id, back=2)["credits_cents"] == 0


def _calendar_card(client, h, db_session):
    """Fees post 2024-04-20 (opening), 2025-05-20 and 2026-05-20; one annual Jan-Dec credit."""
    card_id = _card(client, h, card_name="Calendar Card", open_date="2024-04-20", annual_fee=250)
    client.post(f"/api/cards/{card_id}/benefits", json={
        "benefit_name": "Airline", "benefit_amount": 20000, "frequency": "annual"}, headers=h)
    b = db_session.query(CardBenefit).filter_by(card_id=card_id).first()
    b.amount_used = 20000
    db_session.commit()
    return card_id, b


# Value: protects=a card whose credits all reset on the calendar is judged per calendar year, each Jan-Dec credit in
# its own year only; fails_when=the 2026 credit also counts toward 2025 (the fee-year straddle double count);
# why_new=calendar credits were counted in two fee years; seam=none; no_claim=the frontend label
def test_all_calendar_credits_use_calendar_years(client, auth_headers, db_session):
    card_id, b = _calendar_card(client, auth_headers, db_session)
    client.put(f"/api/cards/{card_id}/benefits/{b.id}/history",
               json={"period_start": "2025-01-01", "amount_used": 5000}, headers=auth_headers)
    v = _value(client, auth_headers, card_id)
    assert v["basis"] == "calendar_year"
    assert (v["window_start"], v["window_end"], v["days_left"]) == ("2026-01-01", "2027-01-01", 24)
    assert v["fee_cents"] == 25000 and v["credits_cents"] == 20000 and v["short_by_cents"] == 5000

    prev = _value(client, auth_headers, card_id, back=1)
    assert (prev["window_start"], prev["window_end"]) == ("2025-01-01", "2026-01-01")
    assert prev["fee_cents"] == 25000 and prev["credits_cents"] == 5000 and not prev["is_current"]

    assert _value(client, auth_headers, card_id, back=2)["fee_cents"] == 25000  # the opening fee
    assert _value(client, auth_headers, card_id, back=3) is None  # 2023: before any fee

    [p] = [p for p in client.get("/api/value", headers=auth_headers).json() if p["card_id"] == card_id]
    assert p["basis"] == "calendar_year" and p["credits_cents"] == 20000


def test_calendar_year_refund_and_signup(client, auth_headers, db_session):
    card_id, _ = _calendar_card(client, auth_headers, db_session)
    client.put(f"/api/cards/{card_id}", json={"signup_bonus_amount": 300, "signup_bonus_type": "cash",
                                              "signup_bonus_earned": True}, headers=auth_headers)
    db_session.add(CardEvent(card_id=card_id, event_type="annual_fee_refund", event_date=date(2026, 6, 1),
                             metadata_json={"annual_fee": 100}))
    db_session.add(CardEvent(card_id=card_id, event_type="annual_fee_refund", event_date=date(2025, 12, 31),
                             metadata_json={"annual_fee": 400}))
    db_session.commit()
    assert _value(client, auth_headers, card_id)["fee_cents"] == 15000
    prev = _value(client, auth_headers, card_id, back=1)
    assert prev["fee_cents"] == 0 and prev["signup_cash_cents"] == 0  # floored at 0
    assert _value(client, auth_headers, card_id, back=2)["signup_cash_cents"] == 30000  # year of the opening fee


def test_calendar_year_charges_an_anniversary_without_a_fee_event(client, auth_headers, db_session):
    card_id, _ = _calendar_card(client, auth_headers, db_session)
    db_session.query(CardEvent).filter_by(card_id=card_id, event_type="annual_fee_posted",
                                          event_date=date(2026, 5, 20)).delete()
    db_session.commit()
    v = _value(client, auth_headers, card_id)
    assert v["fee_cents"] == 25000 and v["fee_expected"] is True
    assert _value(client, auth_headers, card_id, back=1)["fee_expected"] is False


# Value: protects=a December anniversary whose fee posts in January counts in December's calendar year, and a fee
#   dated after today is not charged yet; fails_when=fees are bucketed by posting date (2025 shows 0 and 2026 doubles)
#   or a future-dated fee replaces the projected anniversary; why_new=review found the year-end double count;
#   seam=none; no_claim=refunds that cross Jan 1
def test_calendar_year_late_fee_stays_in_its_anniversary_year(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, card_name="December Card", open_date="2024-11-25", annual_fee=250)
    client.post(f"/api/cards/{card_id}/benefits", json={
        "benefit_name": "Airline", "benefit_amount": 20000, "frequency": "annual"}, headers=auth_headers)
    db_session.query(CardEvent).filter(CardEvent.card_id == card_id, CardEvent.event_type == "annual_fee_posted",
                                       CardEvent.event_date > date(2025, 1, 1)).delete()
    db_session.add(CardEvent(card_id=card_id, event_type="annual_fee_posted", event_date=date(2026, 1, 15),
                             metadata_json={"annual_fee": 250}))
    db_session.add(CardEvent(card_id=card_id, event_type="annual_fee_posted", event_date=date(2026, 12, 27),
                             metadata_json={"annual_fee": 400}))
    db_session.commit()
    assert _value(client, auth_headers, card_id)["fee_cents"] == 25000  # the Dec 25 anniversary projected, not the future $400 fee
    assert _value(client, auth_headers, card_id, back=1)["fee_cents"] == 25000  # the Dec 25, 2025 renewal fee, posted Jan 15, 2026
    assert _value(client, auth_headers, card_id, back=2)["fee_cents"] == 25000  # the opening fee


def test_fees_off_the_open_date_cycle_step_yearly_from_the_posted_fee(client, auth_headers, db_session):
    # Opened 2017-11-16 (modeled anniversary Dec 16), but the issuer bills every Sept 1.
    ids = [_card(client, auth_headers, template_id="chase/ritz_carlton", annual_fee=450, open_date="2017-11-16"),
           _card(client, auth_headers, card_name="No credits", annual_fee=450, open_date="2017-11-16")]
    db_session.query(CardEvent).filter(CardEvent.card_id.in_(ids), CardEvent.event_type == "annual_fee_posted").delete()
    for cid in ids:
        for d in (date(2025, 9, 1), date(2026, 9, 1)):
            db_session.add(CardEvent(card_id=cid, event_type="annual_fee_posted", event_date=d, metadata_json={"annual_fee": 450}))
    ritz, plain = ids
    # A free night the old model keyed at the phantom Dec 16 anniversary, still unexpired today.
    from app.models.card_certificate import CardCertificate
    db_session.add(CardCertificate(card_id=ritz, template_key="anniversary_free_night", period_start=date(2025, 12, 16),
                                   kind="free_night", name="Anniversary Free Night", issued_on=date(2025, 12, 16),
                                   issued_estimated=True, expires_on=date(2026, 12, 16), value_cents=46500))
    db_session.commit()
    v = _value(client, auth_headers, ritz)
    assert v["basis"] == "calendar_year"
    assert v["fee_cents"] == 45000  # Sept 1 only; no phantom Dec 16 fee
    assert v["certificates_cents"] == 46500 and v["verdict"] == "earned"  # the Sept 1 free night, unused
    v = _value(client, auth_headers, ritz, back=1)
    assert v["fee_cents"] == 45000
    assert v["certificates_cents"] == 0  # the Dec 16 row moves to the nearer Sept 1, 2025 fee and expired Sept 1, 2026
    assert sorted(c.period_start for c in db_session.query(CardCertificate).filter_by(card_id=ritz)) == [
        date(2025, 9, 1), date(2026, 9, 1)]
    v = _value(client, auth_headers, plain)
    assert v["basis"] == "fee_year"
    assert (v["window_start"], v["window_end"]) == ("2026-09-01", "2027-09-01")



# Value: protects=the phantom-anniversary cleanup keeps a real unused free night from an earlier fee year, both when a
#   fee year has no fee event (two-year gap) and when a fee posted ten days after the anniversary the row was keyed at,
#   moves a row whose fee posted 61 days late to that fee instead of leaving two (or to the nearer fee), removes one
#   whose fee year already has a row, and keeps an expired row expired;
#   fails_when=cleanup judges a row by the fee window around it; why_new=review found those rows deleted on read;
#   seam=none; no_claim=the current fee year's own row, which _ensure re-keys
def test_phantom_cleanup_keeps_certificates_from_gap_years_and_late_fees(client, auth_headers, db_session):
    from app.models.card_certificate import CardCertificate
    cases = [("2022-02-01", (date(2023, 3, 1), date(2025, 3, 1), date(2026, 3, 1)), date(2024, 3, 1)),
             ("2023-01-10", (date(2024, 1, 10), date(2025, 1, 20), date(2026, 1, 20)), date(2025, 1, 10))]
    for open_date, fees, kept in cases:
        cid = _card(client, auth_headers, template_id="chase/ritz_carlton", annual_fee=450, open_date=open_date)
        db_session.query(CardEvent).filter(CardEvent.card_id == cid, CardEvent.event_type == "annual_fee_posted").delete()
        for d in fees:
            db_session.add(CardEvent(card_id=cid, event_type="annual_fee_posted", event_date=d, metadata_json={"annual_fee": 450}))
        db_session.add(CardCertificate(card_id=cid, template_key="anniversary_free_night", period_start=kept,
                                       kind="free_night", name="Anniversary Free Night", issued_on=kept,
                                       issued_estimated=True, expires_on=kept.replace(year=kept.year + 1), value_cents=46500))
        db_session.commit()
        _value(client, auth_headers, cid)
        starts = {c.period_start for c in db_session.query(CardCertificate).filter_by(card_id=cid)}
        assert kept in starts, (open_date, starts)

    # A stepped-anniversary row whose fee then posted 61 days late moves to the fee date: one free night, not two.
    cid = _card(client, auth_headers, template_id="chase/ritz_carlton", annual_fee=450, open_date="2023-02-01")
    db_session.query(CardEvent).filter(CardEvent.card_id == cid, CardEvent.event_type == "annual_fee_posted").delete()
    for d in (date(2024, 3, 1), date(2025, 3, 1), date(2026, 5, 1)):
        db_session.add(CardEvent(card_id=cid, event_type="annual_fee_posted", event_date=d, metadata_json={"annual_fee": 450}))
    db_session.add(CardCertificate(card_id=cid, template_key="anniversary_free_night", period_start=date(2026, 3, 1),
                                   kind="free_night", name="Anniversary Free Night", issued_on=date(2026, 3, 1),
                                   issued_estimated=True, expires_on=date(2027, 3, 1), value_cents=46500))
    db_session.commit()
    _value(client, auth_headers, cid)
    assert [c.period_start for c in db_session.query(CardCertificate).filter_by(card_id=cid)] == [date(2026, 5, 1)]

    # A phantom whose fee year already has a row is removed, and an expired one is not brought back.
    cid = _card(client, auth_headers, template_id="chase/ritz_carlton", annual_fee=450, open_date="2021-03-01")
    db_session.query(CardEvent).filter(CardEvent.card_id == cid, CardEvent.event_type == "annual_fee_posted").delete()
    for d in (date(2023, 5, 1), date(2024, 5, 1), date(2025, 5, 1), date(2026, 5, 1)):
        db_session.add(CardEvent(card_id=cid, event_type="annual_fee_posted", event_date=d, metadata_json={"annual_fee": 450}))
    for p, exp in ((date(2024, 3, 1), date(2025, 3, 1)), (date(2024, 5, 1), date(2025, 5, 1)), (date(2025, 3, 1), date(2025, 4, 1))):
        db_session.add(CardCertificate(card_id=cid, template_key="anniversary_free_night", period_start=p,
                                       kind="free_night", name="Anniversary Free Night", issued_on=p,
                                       issued_estimated=True, expires_on=exp, value_cents=46500))
    db_session.commit()
    _value(client, auth_headers, cid)
    certs = db_session.query(CardCertificate).filter_by(card_id=cid).all()
    assert {c.period_start: c.expires_on for c in certs} == {
        date(2024, 5, 1): date(2025, 5, 1), date(2025, 5, 1): date(2025, 4, 1), date(2026, 5, 1): date(2027, 6, 26)}  # new row: issued 56 days after the fee
    assert all(c.issued_on <= c.expires_on for c in certs)  # the expired row moved later keeps its issue date

# Generated by /ship coverage audit.
# Value: protects=calendar mode charges no unposted fee on a closed card, and a card with an estimated open date is
#   charged a year after its last posted fee instead of showing $0 earned; fails_when=the status guard is dropped, or
#   unanchored cards project nothing; why_new=review found $0 "earned" years for Plaid-imported cards; seam=none;
#   no_claim=fee-year mode, which has its own guard
# Value (extended): protects=fee_expected follows the projected fee, false on a closed card and true on an estimated
#   card's yearly projection; fails_when=fee_expected is set from anniversary gaps outside the status guard, or only on
#   the anchored step; why_new=the flag was asserted only on an anchored active card; seam=none; no_claim=the UI line
def test_calendar_year_skips_closed_cards_and_projects_estimated_ones_yearly(client, auth_headers, db_session):
    closed, _ = _calendar_card(client, auth_headers, db_session)
    estimated, _ = _calendar_card(client, auth_headers, db_session)
    db_session.query(CardEvent).filter(CardEvent.card_id.in_([closed, estimated]),
                                       CardEvent.event_type == "annual_fee_posted",
                                       CardEvent.event_date == date(2026, 5, 20)).delete()
    db_session.get(Card, closed).status = "closed"
    db_session.get(Card, estimated).open_date_estimated = True
    db_session.commit()
    c = _value(client, auth_headers, closed)
    assert c["fee_cents"] == 0 and c["fee_expected"] is False
    v = _value(client, auth_headers, estimated)
    assert v["basis"] == "calendar_year" and v["fee_cents"] == 25000  # 2025-05-20 + one year
    assert v["fee_expected"] is True


# Generated by /ship coverage audit.
# Value: protects=in calendar mode a renewal fee is not the opening fee when the opening fee event was deleted, so no
#   signup bonus; fails_when=is_first ignores the open-date check; why_new=the renewal test covers fee years only;
#   seam=none; no_claim=which fee a moved opening fee belongs to
def test_calendar_year_renewal_is_not_the_first_year_without_the_opening_fee(client, auth_headers, db_session):
    card_id, _ = _calendar_card(client, auth_headers, db_session)
    client.put(f"/api/cards/{card_id}", json={"signup_bonus_amount": 300, "signup_bonus_type": "cash",
                                              "signup_bonus_earned": True}, headers=auth_headers)
    db_session.query(CardEvent).filter_by(card_id=card_id, event_type="annual_fee_posted",
                                          event_date=date(2024, 4, 20)).delete()
    db_session.commit()
    prev = _value(client, auth_headers, card_id, back=1)
    assert prev["window_start"] == "2025-01-01" and prev["signup_cash_cents"] == 0


# Generated by /ship coverage audit.
# Value: protects=a retired cardiversary credit keeps fee years, and a spend-threshold benefit does not block calendar
#   years; fails_when=uses_calendar_year skips retired credits or checks every benefit type; why_new=only active credit
#   mixes were tested; seam=none; no_claim=how retired credits are summed
def test_calendar_basis_counts_retired_credits_and_ignores_spend_thresholds(client, auth_headers, db_session):
    retired, _ = _calendar_card(client, auth_headers, db_session)
    client.post(f"/api/cards/{retired}/benefits", json={
        "benefit_name": "Old Travel", "benefit_amount": 5000, "frequency": "annual",
        "reset_type": "cardiversary"}, headers=auth_headers)
    db_session.query(CardBenefit).filter_by(card_id=retired, benefit_name="Old Travel").one().retired = True
    spend, _ = _calendar_card(client, auth_headers, db_session)
    client.post(f"/api/cards/{spend}/benefits", json={
        "benefit_name": "Spend Night", "benefit_amount": 1500000, "frequency": "annual",
        "reset_type": "cardiversary", "benefit_type": "spend_threshold"}, headers=auth_headers)
    db_session.commit()
    assert _value(client, auth_headers, retired)["basis"] == "fee_year"
    assert _value(client, auth_headers, spend)["basis"] == "calendar_year"


def test_earned_with_points(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, card_name="Points Card", open_date="2025-10-01", annual_fee=250)
    client.post(f"/api/cards/{card_id}/benefits", json={
        "benefit_name": "Dining", "benefit_amount": 1000, "frequency": "monthly",
        "reset_type": "cardiversary"}, headers=auth_headers)  # keeps fee years
    client.post(f"/api/cards/{card_id}/certificates", json={
        "kind": "points", "name": "Anniversary points", "issued_on": "2026-11-05",
        "points": 10000, "program": "amex_mr"}, headers=auth_headers)
    b = db_session.query(CardBenefit).filter_by(card_id=card_id).first()
    b.amount_used = 1000  # December
    db_session.commit()
    v = _value(client, auth_headers, card_id)
    assert v["window_start"] == "2026-11-01"
    assert v["realized_cents"] == 1000
    assert v["points_low_cents"] == 15000
    assert v["verdict"] == "short"  # 1000 + 15000 < 25000
    client.put(f"/api/cards/{card_id}/benefits/{b.id}/history",
               json={"period_start": "2026-11-01", "amount_used": 9000}, headers=auth_headers)
    v = _value(client, auth_headers, card_id)
    assert v["credits_cents"] == 10000 and v["verdict"] == "earned_with_points"


def test_signup_bonus_only_in_first_fee_year(client, auth_headers):
    card_id = _card(client, auth_headers, open_date="2024-01-01", annual_fee=95,
                    signup_bonus_amount=200, signup_bonus_type="cash", signup_bonus_earned=True)
    assert _value(client, auth_headers, card_id)["signup_cash_cents"] == 0  # third fee year
    first = _value(client, auth_headers, card_id, back=2)  # fees: 2024-01-01, 2025-02-01, 2026-02-01
    assert first["signup_cash_cents"] == 20000 and first["verdict"] == "earned"


def test_signup_points_use_the_template_program(client, auth_headers):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2026-06-01",
                    signup_bonus_amount=30000, signup_bonus_type="points", signup_bonus_earned=True)
    v = _value(client, auth_headers, card_id)
    [p] = [p for p in v["points_items"] if p["name"].startswith("Signup")]
    assert (p["program"], p["low_cents"]) == ("hyatt", 42000)
    assert v["in_hand"] == []  # no anniversary night in the first card year


def test_refund_lowers_the_fee(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, open_date="2025-10-01", annual_fee=95)
    db_session.add(CardEvent(card_id=card_id, event_type="annual_fee_refund", event_date=date(2026, 11, 20),
                             metadata_json={"annual_fee": 95}))
    db_session.commit()
    v = _value(client, auth_headers, card_id)
    assert v["fee_cents"] == 0 and v["verdict"] == "earned"


def test_spend_threshold_award_is_created_once(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    b = db_session.query(CardBenefit).filter_by(card_id=card_id, benefit_type="spend_threshold").first()
    b.amount_used = b.benefit_amount
    db_session.commit()
    for _ in range(2):
        certs = client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()
    names = sorted(c["name"] for c in certs)
    assert names == ["Anniversary Free Night (Category 1-4)", "Free Night Award (Category 1-4)"]


# Generated by /ship coverage audit.
# Value: protects=a spend award with no published value (Atmos Ascent companion fare) is issued with no value
#   and counts 0 until the owner enters a price; fails_when=the template award is dropped or renamed, or a
#   value-less award gets a made-up value or is skipped; why_new=every other tested award has a published value;
#   seam=none; no_claim=fare price accuracy (owner-entered price stands in)
def test_spend_award_without_a_published_value_counts_after_a_price(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, template_id="boa/atmos_ascent", annual_fee=95, open_date="2024-03-10")
    b = db_session.query(CardBenefit).filter_by(card_id=card_id, benefit_type="spend_threshold").one()
    b.amount_used = b.benefit_amount
    db_session.commit()
    [cert] = client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()
    assert (cert["template_key"], cert["kind"], cert["value_cents"]) == ("spend_companion_fare", "companion", None)
    assert _value(client, auth_headers, card_id)["certificates_cents"] == 0
    client.put(f"/api/cards/{card_id}/certificates/{cert['id']}",
               json={"redeemed_on": "2026-12-01", "redeemed_value_cents": 18000}, headers=auth_headers)
    assert _value(client, auth_headers, card_id)["certificates_cents"] == 18000


def test_template_certificates_cannot_be_deleted_but_manual_ones_can(client, auth_headers):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    [auto] = client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()
    assert client.delete(f"/api/cards/{card_id}/certificates/{auto['id']}", headers=auth_headers).status_code == 400
    manual = client.post(f"/api/cards/{card_id}/certificates", json={
        "kind": "free_night", "name": "Retention night", "issued_on": "2026-08-01", "value_cents": 20000,
    }, headers=auth_headers).json()
    assert client.delete(f"/api/cards/{card_id}/certificates/{manual['id']}", headers=auth_headers).status_code == 204


def test_portfolio_lists_cards_with_a_fee(client, auth_headers):
    _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, card_name="Hyatt", open_date="2024-03-10")
    _card(client, auth_headers, card_name="No Fee", open_date="2024-03-10")
    rows = client.get("/api/value", headers=auth_headers).json()
    assert [r["card_name"] for r in rows] == ["Hyatt"]


# protects=the dashboard's certificate list covers every active card, not only cards with a fee this year;
#   fails_when=the list reuses /api/value's fee filter or keeps redeemed ones; no_claim=expiry (in_hand tests cover it)
def test_certificates_in_hand_include_cards_whose_fee_was_refunded(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    _card(client, auth_headers, card_name="No Fee", open_date="2024-03-10")
    [cert] = client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()
    v = _value(client, auth_headers, card_id)
    db_session.add(CardEvent(card_id=card_id, event_type="annual_fee_refund", event_date=date.fromisoformat(v["window_start"]),
                             metadata_json={"annual_fee": 95}))
    db_session.commit()
    assert [r["card_id"] for r in client.get("/api/value", headers=auth_headers).json()] == []
    rows = client.get("/api/value/certificates", headers=auth_headers).json()
    assert [(r["card_id"], r["id"]) for r in rows] == [(card_id, cert["id"])]
    client.put(f"/api/cards/{card_id}/certificates/{cert['id']}", json={"redeemed_on": "2026-04-01"}, headers=auth_headers)
    assert client.get("/api/value/certificates", headers=auth_headers).json() == []


def test_certificates_round_trip_through_export(client, auth_headers):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    [cert] = client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()
    client.put(f"/api/cards/{card_id}/certificates/{cert['id']}",
               json={"redeemed_on": "2026-11-01", "redeemed_value_cents": 31050}, headers=auth_headers)
    export = client.get("/api/profiles/export", headers=auth_headers).json()
    [exported] = export["profiles"][0]["cards"][0]["certificates"]
    assert exported["value"] == 240 and exported["redeemed_value"] == 310.5

    assert client.post("/api/profiles/import?mode=new", json=export, headers=auth_headers).status_code == 200
    cards = [c for c in client.get("/api/cards", headers=auth_headers).json() if c["id"] != card_id]
    [imported] = client.get(f"/api/cards/{cards[0]['id']}/certificates", headers=auth_headers).json()
    assert imported["redeemed_on"] == "2026-11-01" and imported["redeemed_value_cents"] == 31050


# Generated by /ship coverage audit.
# Value: protects=no certificate rows are invented for a closed card or one whose open date is only estimated;
#   fails_when=the status/open_date_estimated guard in ensure_certificates is dropped or inverted;
#   why_new=every existing test uses an active card with a real open date; seam=none;
#   no_claim=what happens to rows created before the card closed
def test_no_certificates_for_closed_or_estimated_cards(client, auth_headers, db_session):
    from app.models.card import Card
    closed = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    estimated = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    db_session.get(Card, closed).status = "closed"
    db_session.get(Card, estimated).open_date_estimated = True
    db_session.commit()
    for card_id in (closed, estimated):
        assert client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json() == []


# Generated by /ship coverage audit.
# Value: protects=a spend threshold met in an earlier period issues its award dated at that period's end,
#   and a long-expired one is skipped; fails_when=history rows are ignored, the issue date is wrong,
#   or the expiry skip is removed/inverted; why_new=existing test only covers the current period; seam=none;
#   no_claim=exact period-end convention beyond the date the API reports
def test_spend_threshold_award_from_an_earlier_period(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    b = db_session.query(CardBenefit).filter_by(card_id=card_id, benefit_type="spend_threshold").first()
    for start in ("2024-03-10", "2025-03-10"):
        r = client.put(f"/api/cards/{card_id}/benefits/{b.id}/history",
                       json={"period_start": start, "amount_used": b.benefit_amount}, headers=auth_headers)
        assert r.status_code == 200, r.text
    certs = client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()
    spend = [c for c in certs if c["template_key"] == "spend_free_night"]
    # 2024 period: issued ~2025-03, expired ~2026-03, so skipped. 2025 period: issued ~2026-03, still valid.
    assert [c["period_start"] for c in spend] == ["2025-03-10"]
    assert spend[0]["issued_on"].startswith("2026-03")


# Generated by /ship coverage audit.
# Value: protects=the value and certificate routes refuse another user's card and an out-of-range back;
#   fails_when=the router stops calling _get_card or the back bounds check is removed;
#   why_new=no cross-user or bounds test for these new routes; seam=none; no_claim=admin access rules
def test_value_routes_refuse_other_users_and_bad_back(client, multi_user_headers):
    h = multi_user_headers
    card_id = _card(client, h, annual_fee=95, open_date="2025-10-01")
    assert client.get(f"/api/cards/{card_id}/value?back=-1", headers=h).status_code == 400
    assert client.get(f"/api/cards/{card_id}/value?back=31", headers=h).status_code == 400
    cert = client.post(f"/api/cards/{card_id}/certificates", json={
        "kind": "free_night", "name": "Night", "issued_on": "2026-08-01"}, headers=h).json()
    r = client.post("/api/admin/users", headers=h, json={"username": "other", "password": "otherpass123"})
    assert r.status_code in (200, 201), r.text
    tok = client.post("/api/auth/login", json={"username": "other", "password": "otherpass123"}).json()["access_token"]
    other = {"Authorization": f"Bearer {tok}"}
    base = f"/api/cards/{card_id}"
    assert client.get(f"{base}/value", headers=other).status_code == 404
    assert client.get(f"{base}/certificates", headers=other).status_code == 404
    assert client.post(f"{base}/certificates", json={"name": "x", "issued_on": "2026-08-01"}, headers=other).status_code == 404
    assert client.put(f"{base}/certificates/{cert['id']}", json={"redeemed_on": "2026-09-01"}, headers=other).status_code == 404
    assert client.delete(f"{base}/certificates/{cert['id']}", headers=other).status_code == 404
    assert client.get("/api/value", headers=other).json() == []


# Generated by /ship coverage audit.
# Value: protects=a missing or broken _programs.yaml leaves points unvalued and records an error instead of
#   failing the template load; fails_when=the try/except or the exists() check is removed; why_new=only the
#   happy path is tested; seam=none; no_claim=how load errors are surfaced in the UI
def test_programs_file_missing_or_broken(tmp_path):
    from app.services.template_loader import _load_programs
    errors: list[str] = []
    assert _load_programs(tmp_path / "_programs.yaml", errors) == {} and errors == []
    bad = tmp_path / "_programs.yaml"
    bad.write_text("programs:\n  x:\n    name: X\n")  # no cpp_low/cpp_high
    assert _load_programs(bad, errors) == {}
    assert errors and errors[0].startswith("_programs.yaml")


# Value: protects=the current fee year steps on by anniversary when no fee event was created for it;
# fails_when=fee_window only reads fee events (stale year, days_left 0, no anniversary award);
# why_new=other tests create cards with past open dates, so backfill writes every fee event; seam=none;
# no_claim=Plaid-posted fees (covered by the moved-fee test below)
def test_current_fee_year_without_a_fee_event(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    # As if the card was added in 2025: the 2026 renewal never got an approximate fee event.
    db_session.query(CardEvent).filter_by(card_id=card_id, event_type="annual_fee_posted",
                                          event_date=date(2026, 4, 10)).delete()
    db_session.commit()
    v = _value(client, auth_headers, card_id)
    assert v["window_start"] == "2026-04-10" and v["window_end"] == "2027-04-10"
    assert v["fee_cents"] == 9500 and v["days_left"] > 0 and v["fee_expected"] is True
    assert [c["period_start"] for c in v["in_hand"]] == ["2026-04-10"]
    prev = _value(client, auth_headers, card_id, back=1)
    assert prev["window_start"] == "2025-04-10" and prev["window_end"] == "2026-04-10"
    assert prev["fee_expected"] is False


# Value: protects=a posted fee that replaces an approximate one on another date re-keys the anniversary
# certificate instead of adding a second one; fails_when=_ensure matches period_start exactly;
# why_new=no test moved a fee event; seam=none; no_claim=the Plaid sync path itself (event moved directly)
def test_moved_fee_event_does_not_duplicate_the_anniversary_certificate(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers)
    ev = db_session.query(CardEvent).filter_by(card_id=card_id, event_type="annual_fee_posted",
                                               event_date=date(2026, 4, 10)).one()
    ev.event_date = date(2026, 4, 28)
    db_session.commit()
    certs = client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()
    anniversary = [c for c in certs if c["template_key"] == "anniversary_free_night"]
    # Extended by /ship coverage audit.
    # Value: protects=a re-keyed estimated free night is re-dated 56 days after the moved fee, and a row stored before
    #   issue_delay_days keeps its dates on read; fails_when=re-key ignores the delay, or _ensure re-dates matching rows;
    #   why_new=this test checked period_start only, no test held a pre-delay row; seam=none;
    #   no_claim=Ritz (same code path, Hyatt template only)
    assert [(c["period_start"], c["issued_on"], c["expires_on"]) for c in anniversary] == [
        ("2026-04-28", "2026-06-23", "2027-06-23")]

    from app.models.card_certificate import CardCertificate
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    db_session.add(CardCertificate(card_id=card_id, template_key="anniversary_free_night", period_start=date(2026, 4, 10),
                                   kind="free_night", name="Anniversary Free Night (Category 1-4)",
                                   issued_on=date(2026, 4, 10), issued_estimated=True, expires_on=date(2027, 4, 10),
                                   value_cents=24000))
    db_session.commit()
    certs = client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()
    assert [(c["period_start"], c["issued_on"], c["expires_on"]) for c in certs
            if c["template_key"] == "anniversary_free_night"] == [("2026-04-10", "2026-04-10", "2027-04-10")]


# Value: protects=lowering spend below the threshold removes the unused award it created, but keeps a used one;
# fails_when=awards are only ever added; why_new=created_once test only raises usage; seam=none;
# no_claim=history periods (only the current period is corrected)
def test_spend_award_goes_away_when_usage_is_corrected(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    b = db_session.query(CardBenefit).filter_by(card_id=card_id, benefit_type="spend_threshold").first()
    b.amount_used = b.benefit_amount
    db_session.commit()
    keys = lambda: [c["template_key"] for c in client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()]
    assert "spend_free_night" in keys()
    b.amount_used = b.benefit_amount - 100
    db_session.commit()
    assert "spend_free_night" not in keys()


# Value: protects=correcting an earlier spend period below its threshold removes the unused award it
# created; fails_when=the usage_periods loop skips short periods without cleanup; why_new=the earlier
# test only corrected the current period; seam=none; no_claim=a redeemed award (kept on purpose)
def test_spend_award_goes_away_when_history_is_corrected(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    b = db_session.query(CardBenefit).filter_by(card_id=card_id, benefit_type="spend_threshold").first()
    url = f"/api/cards/{card_id}/benefits/{b.id}/history"
    keys = lambda: [c["period_start"] for c in client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()
                    if c["template_key"] == "spend_free_night"]
    client.put(url, json={"period_start": "2025-03-10", "amount_used": b.benefit_amount}, headers=auth_headers)
    assert keys() == ["2025-03-10"]
    client.put(url, json={"period_start": "2025-03-10", "amount_used": b.benefit_amount - 100}, headers=auth_headers)
    assert keys() == []


# Value: protects=a fee event whose metadata holds a non-finite fee falls back to the card's fee instead of
# a 500; fails_when=_fee_dollars accepts nan/inf; why_new=no test fed bad metadata; seam=none
@pytest.mark.parametrize("bad", ["nan", "inf"])
def test_non_finite_fee_metadata_uses_the_card_fee(client, auth_headers, db_session, bad):
    card_id = _card(client, auth_headers, annual_fee=95, open_date="2024-03-10")
    ev = db_session.query(CardEvent).filter_by(card_id=card_id, event_type="annual_fee_posted",
                                               event_date=date(2026, 4, 10)).one()
    ev.metadata_json = {**(ev.metadata_json or {}), "annual_fee": bad}
    db_session.commit()
    assert _value(client, auth_headers, card_id)["fee_cents"] == 9500


# Value: protects=a fee that posts a few days before its anniversary starts the current fee year itself
# instead of a 10-day stub followed by a made-up year; fails_when=fee years step by the open-date schedule
# from the posted date; why_new=the moved-fee test only moved a fee later; seam=none; no_claim=product changes
def test_fee_posted_before_its_anniversary_starts_the_fee_year(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    ev = db_session.query(CardEvent).filter_by(card_id=card_id, event_type="annual_fee_posted",
                                               event_date=date(2026, 4, 10)).one()
    ev.event_date = date(2026, 3, 31)
    db_session.commit()
    v = _value(client, auth_headers, card_id)
    assert (v["window_start"], v["window_end"]) == ("2026-03-31", "2027-04-10")
    assert _value(client, auth_headers, card_id, back=1)["window_start"] == "2025-04-10"


# Value: protects=an auto-created award the owner edited survives a usage correction below the threshold;
# fails_when=the update route leaves issued_estimated true for name/value/notes edits; why_new=the drop
# tests never edited the row first; seam=none
def test_edited_spend_award_survives_a_usage_correction(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    b = db_session.query(CardBenefit).filter_by(card_id=card_id, benefit_type="spend_threshold").first()
    b.amount_used = b.benefit_amount
    db_session.commit()
    certs = client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()
    [award] = [c for c in certs if c["template_key"] == "spend_free_night"]
    r = client.put(f"/api/cards/{card_id}/certificates/{award['id']}", json={"notes": "Booked for June"},
                   headers=auth_headers)
    assert r.status_code == 200, r.text
    b.amount_used = b.benefit_amount - 100
    db_session.commit()
    certs = client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()
    assert [c["notes"] for c in certs if c["template_key"] == "spend_free_night"] == ["Booked for June"]


# Generated by /ship coverage audit.
# Value: protects=a card with no open date gets a one-year fee window from its posted fee;
# fails_when=the no-open-date branch of fee_window is removed (crash) or returns a wrong end;
# why_new=every other test sets an open date; seam=none; no_claim=anniversary stepping (needs an open date)
def test_fee_year_without_an_open_date_runs_one_year(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, annual_fee=95)
    db_session.add(CardEvent(card_id=card_id, event_type="annual_fee_posted", event_date=date(2026, 5, 1),
                             metadata_json={"annual_fee": 95}))
    db_session.commit()
    v = _value(client, auth_headers, card_id)
    assert (v["window_start"], v["window_end"]) == ("2026-05-01", "2027-05-01")
    assert v["fee_cents"] == 9500


# Generated by /ship coverage audit.
# Value: protects=points in a program with no valuation show without a range and add nothing to the verdict;
# fails_when=_points_item assumes the program exists (KeyError, 500) or counts unvalued points;
# why_new=all points tests use programs in _programs.yaml; seam=none; no_claim=none beyond protects
def test_points_in_an_unvalued_program_count_zero(client, auth_headers):
    card_id = _card(client, auth_headers, open_date="2025-10-01", annual_fee=250)
    r = client.post(f"/api/cards/{card_id}/certificates", json={
        "kind": "points", "name": "Bonus points", "issued_on": "2026-11-05",
        "points": 50000, "program": "made_up_program"}, headers=auth_headers)
    assert r.status_code == 201, r.text
    v = _value(client, auth_headers, card_id)
    [p] = v["points_items"]
    assert (p["program_name"], p["low_cents"], p["high_cents"]) == (None, None, None)
    assert v["points_low_cents"] == 0 and v["verdict"] == "short" and v["short_by_cents"] == 25000


# Generated by /ship coverage audit.
# Value: protects="Not used yet" leaves out expired and redeemed certificates and keeps undated ones;
# fails_when=the expiry or redeemed filter on in_hand is dropped or inverted; why_new=no test held an
# expired certificate; seam=none; no_claim=sort order beyond soonest expiry first
def test_in_hand_drops_expired_certificates(client, auth_headers):
    card_id = _card(client, auth_headers, open_date="2025-10-01", annual_fee=250)
    for name, expires in (("Expired night", "2026-12-07"), ("Valid night", "2026-12-08"), ("Undated night", None)):
        client.post(f"/api/cards/{card_id}/certificates", json={
            "kind": "free_night", "name": name, "issued_on": "2026-01-01", "expires_on": expires}, headers=auth_headers)
    names = [c["name"] for c in _value(client, auth_headers, card_id)["in_hand"]]
    assert names == ["Valid night", "Undated night"]


# Generated by /ship coverage audit.
# Value: protects="Expired unused" lists only the fee year's own lapsed certificates, soonest expiry first, and the
#   previous fee year (back=1) lists its own; fails_when=the list reads card.certificates instead of the window, drops
#   the points filter, or loses the sort; why_new=the existing test has one template certificate in one window;
#   seam=none; no_claim=certificates with no expiry (never listed) beyond the filter itself
def test_expired_unused_is_scoped_to_its_fee_year(client, auth_headers):
    card_id = _card(client, auth_headers, open_date="2025-10-01", annual_fee=250)
    for kind, name, issued, expires in (("free_night", "Old night", "2026-05-01", "2026-08-01"),
                                        ("free_night", "Late night", "2026-11-05", "2026-12-05"),
                                        ("free_night", "Early night", "2026-11-02", "2026-11-20"),
                                        ("points", "Lapsed points", "2026-11-05", "2026-12-01")):
        r = client.post(f"/api/cards/{card_id}/certificates", json={
            "kind": kind, "name": name, "issued_on": issued, "expires_on": expires,
            "points": 1000 if kind == "points" else None}, headers=auth_headers)
        assert r.status_code in (200, 201), r.text
    v = _value(client, auth_headers, card_id)
    assert v["window_start"] == "2026-11-01"
    assert [c["name"] for c in v["expired_unused"]] == ["Early night", "Late night"]
    prev = _value(client, auth_headers, card_id, back=1)
    assert [c["name"] for c in prev["expired_unused"]] == ["Old night"]


# Generated by /ship coverage audit.
# Value: protects=an unused certificate with no expiry, or expiring today, counts toward the earn-back, and one dated
#   after today does not; fails_when=the expires_on None case, the issued_on <= today guard, or the >= on expiry is
#   dropped or inverted; why_new=the new test covers only a template certificate with an expiry; seam=none;
#   no_claim=none beyond protects
def test_unused_certificate_counts_without_expiry_and_not_before_issue(client, auth_headers):
    card_id = _card(client, auth_headers, open_date="2025-10-01", annual_fee=250)
    for name, issued, expires, cents in (("Undated night", "2026-11-15", None, 20000),
                                         ("Expires today", "2026-11-15", "2026-12-08", 5000),
                                         ("Future night", "2027-01-15", None, 30000)):
        client.post(f"/api/cards/{card_id}/certificates", json={
            "kind": "free_night", "name": name, "issued_on": issued, "expires_on": expires,
            "value_cents": cents}, headers=auth_headers)
    v = _value(client, auth_headers, card_id)
    assert v["window_start"] == "2026-11-01" and v["window_end"] == "2027-11-01"  # all three issued inside
    assert v["certificates_cents"] == 25000
    assert sorted(c["name"] for c in v["redeemed"]) == ["Expires today", "Undated night"]
    assert sorted(c["name"] for c in v["in_hand"]) == ["Expires today", "Undated night"]  # not yet issued: not in hand


# Generated by /ship coverage audit.
# Value: protects=sending name or issued_on as null leaves them unchanged instead of a 500 on a NOT NULL
# column; fails_when=the null-pop guards in update_certificate_endpoint are removed; why_new=no test sent
# null for those fields; seam=none; no_claim=Postgres error text (runs on SQLite here)
def test_null_name_or_issued_on_is_ignored_on_update(client, auth_headers):
    card_id = _card(client, auth_headers, open_date="2025-10-01", annual_fee=250)
    cert = client.post(f"/api/cards/{card_id}/certificates", json={
        "kind": "free_night", "name": "Night", "issued_on": "2026-08-01"}, headers=auth_headers).json()
    r = client.put(f"/api/cards/{card_id}/certificates/{cert['id']}",
                   json={"name": None, "issued_on": None, "notes": "kept"}, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert (r.json()["name"], r.json()["issued_on"], r.json()["notes"]) == ("Night", "2026-08-01", "kept")


# Value: protects=a points file with a non-finite cpp is refused as broken instead of breaking value requests;
# fails_when=_load_programs accepts nan/inf; why_new=the broken-file test only dropped the cpp keys; seam=none
@pytest.mark.parametrize("bad", [".nan", ".inf", "-1"])
def test_programs_file_with_a_non_finite_cpp_is_refused(tmp_path, bad):
    from app.services.template_loader import _load_programs
    f = tmp_path / "_programs.yaml"
    f.write_text(f"programs:\n  x:\n    name: X\n    cpp_low: {bad}\n    cpp_high: 2.0\n")
    errors: list[str] = []
    assert _load_programs(f, errors) == {} and errors


# Value: protects=a certificate cannot be marked used on a later date, so it never counts toward a fee
# before it is used; fails_when=the update route accepts a future redeemed_on; why_new=no test sent a
# future date; seam=none; no_claim=imported files
def test_certificate_cannot_be_marked_used_in_the_future(client, auth_headers):
    card_id = _card(client, auth_headers, annual_fee=95, open_date="2024-03-10")
    cert = client.post(f"/api/cards/{card_id}/certificates", json={"name": "Free night", "issued_on": "2026-04-10"},
                       headers=auth_headers).json()
    url = f"/api/cards/{card_id}/certificates/{cert['id']}"
    assert client.put(url, json={"redeemed_on": "2026-12-09"}, headers=auth_headers).status_code == 400
    assert client.put(url, json={"redeemed_on": "2026-12-08"}, headers=auth_headers).status_code == 200


# Value: protects=when the opening fee event is gone, the first renewal is not treated as the first fee year
# (signup cash stays out, the anniversary night is created); fails_when=is_first is taken from the earliest
# fee event; why_new=every other test keeps the opening fee event; seam=none
def test_renewal_is_not_the_first_fee_year_without_the_opening_fee(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10",
                    signup_bonus_amount=200, signup_bonus_type="cash", signup_bonus_earned=True)
    db_session.query(CardEvent).filter(CardEvent.card_id == card_id, CardEvent.event_type == "annual_fee_posted",
                                       CardEvent.event_date < date(2026, 1, 1)).delete()
    db_session.commit()
    v = _value(client, auth_headers, card_id)
    assert v["window_start"] == "2026-04-10" and v["signup_cash_cents"] == 0
    assert [c["template_key"] for c in v["in_hand"]] == ["anniversary_free_night"]


# Value: protects=a template certificate the card's current template no longer defines can be deleted;
# fails_when=delete refuses every row with a template_key; why_new=the delete test kept the template; seam=none
def test_template_certificate_can_be_deleted_after_the_template_drops_it(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, template_id="chase/hyatt", annual_fee=95, open_date="2024-03-10")
    [auto] = client.get(f"/api/cards/{card_id}/certificates", headers=auth_headers).json()
    card = db_session.get(Card, card_id)
    card.template_id = None
    db_session.commit()
    assert client.delete(f"/api/cards/{card_id}/certificates/{auto['id']}", headers=auth_headers).status_code == 204


# Value: protects=only one fee year is the first, even with a second fee event close to opening (signup cash
# counted once); fails_when=is_first is any window starting within 45 days of opening; why_new=the renewal
# test had no near-open duplicate; seam=none
def test_only_one_fee_year_is_the_first(client, auth_headers, db_session):
    card_id = _card(client, auth_headers, open_date="2026-01-01", annual_fee=95,
                    signup_bonus_amount=200, signup_bonus_type="cash", signup_bonus_earned=True)
    db_session.add(CardEvent(card_id=card_id, event_type="annual_fee_posted", event_date=date(2026, 1, 20),
                             metadata_json={"annual_fee": 95}))
    db_session.commit()
    first, current = _value(client, auth_headers, card_id, back=1), _value(client, auth_headers, card_id)
    assert (first["signup_cash_cents"], current["signup_cash_cents"]) == (20000, 0)


# Value: protects=after a product change that resets the fee anniversary, fee years run from the change date;
# fails_when=fee_window steps from the open date (2026-09-01 window ends 2027-04-10, or the stepped-on year
# starts 2026-04-10); why_new=no test product-changed a card; seam=none; no_claim=a change without the reset
def _product_changed_card(client, h):
    card_id = _card(client, h, annual_fee=95, open_date="2024-03-10")
    r = client.post(f"/api/cards/{card_id}/product-change", json={
        "new_card_name": "Changed Card", "change_date": "2025-09-01", "new_annual_fee": 250}, headers=h)
    assert r.status_code == 200, r.text
    return card_id


def test_fee_year_after_a_product_change_runs_from_the_change_date(client, auth_headers):
    card_id = _product_changed_card(client, auth_headers)
    v = _value(client, auth_headers, card_id)
    assert (v["window_start"], v["window_end"]) == ("2026-09-01", "2027-09-01")
    prev = _value(client, auth_headers, card_id, back=1)
    assert (prev["window_start"], prev["window_end"]) == ("2025-09-01", "2026-09-01")
    assert prev["fee_cents"] == 25000


def test_stepped_on_fee_year_after_a_product_change(client, auth_headers, db_session):
    card_id = _product_changed_card(client, auth_headers)
    # As if no fee event was written for the 2026 renewal.
    db_session.query(CardEvent).filter_by(card_id=card_id, event_type="annual_fee_posted",
                                          event_date=date(2026, 9, 1)).delete()
    db_session.commit()
    v = _value(client, auth_headers, card_id)
    assert (v["window_start"], v["window_end"]) == ("2026-09-01", "2027-09-01")


def test_product_change_without_reset_keeps_the_open_date_anniversary(client, auth_headers):
    card_id = _card(client, auth_headers, annual_fee=95, open_date="2024-03-10")
    r = client.post(f"/api/cards/{card_id}/product-change", json={
        "new_card_name": "Changed Card", "change_date": "2025-09-01", "new_annual_fee": 250,
        "reset_af_anniversary": False}, headers=auth_headers)
    assert r.status_code == 200, r.text
    v = _value(client, auth_headers, card_id)
    assert (v["window_start"], v["window_end"]) == ("2026-04-10", "2027-04-10")


def test_product_change_from_before_the_reset_flag_still_resets(client, auth_headers, db_session):
    card_id = _product_changed_card(client, auth_headers)
    ev = db_session.query(CardEvent).filter_by(card_id=card_id, event_type="product_change").one()
    ev.metadata_json = {k: v for k, v in ev.metadata_json.items() if k != "reset_af_anniversary"}
    db_session.commit()
    v = _value(client, auth_headers, card_id)
    assert (v["window_start"], v["window_end"]) == ("2026-09-01", "2027-09-01")


# Value: protects=in calendar mode a late-November anniversary's free night, issued 56 days later in January,
#   counts in the anniversary's year with that year's fee; fails_when=calendar mode places it by issued_on, so
#   one year shows the fee with no night; why_new=review found the delay pushed Ritz nights into the next year;
#   seam=none; no_claim=fee-year mode (start + 56 days stays inside the fee year)
def test_calendar_year_counts_a_delayed_free_night_in_its_anniversary_year(client, auth_headers, db_session):
    from app.models.card_certificate import CardCertificate
    card_id = _card(client, auth_headers, template_id="chase/ritz_carlton", annual_fee=450, open_date="2024-10-20")
    # The row last year's read would have created: anniversary 2025-11-20, issued 56 days later.
    db_session.add(CardCertificate(card_id=card_id, template_key="anniversary_free_night", period_start=date(2025, 11, 20),
                                   kind="free_night", name="Anniversary Free Night", issued_on=date(2026, 1, 15),
                                   issued_estimated=True, expires_on=date(2027, 1, 15), value_cents=46500))
    db_session.commit()
    last = _value(client, auth_headers, card_id, back=1)
    assert last["basis"] == "calendar_year" and last["window_start"] == "2025-01-01"
    assert last["certificates_cents"] == 46500  # 2025-11-20 anniversary night, issued 2026-01-15
    assert _value(client, auth_headers, card_id)["certificates_cents"] == 0  # 2026's night is not issued yet

    # A December anniversary whose fee posts in January: the night is keyed at the fee date, but it
    # counts with that fee in the anniversary's year.
    card_id = _card(client, auth_headers, template_id="chase/ritz_carlton", annual_fee=450, open_date="2024-11-20")
    db_session.query(CardEvent).filter(CardEvent.card_id == card_id, CardEvent.event_type == "annual_fee_posted").delete()
    for d in (date(2024, 11, 20), date(2026, 1, 3)):
        db_session.add(CardEvent(card_id=card_id, event_type="annual_fee_posted", event_date=d, metadata_json={"annual_fee": 450}))
    db_session.add(CardCertificate(card_id=card_id, template_key="anniversary_free_night", period_start=date(2026, 1, 3),
                                   kind="free_night", name="Anniversary Free Night", issued_on=date(2026, 2, 28),
                                   issued_estimated=True, expires_on=date(2027, 2, 28), value_cents=46500))
    db_session.commit()
    last = _value(client, auth_headers, card_id, back=1)
    assert (last["fee_cents"], last["certificates_cents"]) == (45000, 46500)
