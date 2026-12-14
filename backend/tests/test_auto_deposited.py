"""Credits the issuer deposits by itself (Uber Cash, Bilt Cash) count as fully used every period."""
from datetime import date

import pytest

from app.models.card_benefit import CardBenefit
from app.services.template_sync import sync_cards_to_templates

state = {"today": date(2026, 12, 8)}


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr("app.services.benefit_service.get_today", lambda db, user_id=None: state["today"])


def _platinum(client, h):
    profile = client.post("/api/profiles", json={"name": "Auto"}, headers=h).json()
    return client.post("/api/cards", json={
        "profile_id": profile["id"], "card_name": "Platinum", "issuer": "Amex",
        "open_date": "2024-01-15", "template_id": "amex/platinum",
    }, headers=h).json()["id"]


def _by_name(client, h, card_id):
    return {b["benefit_name"]: b for b in client.get(f"/api/cards/{card_id}/benefits", headers=h).json()}


def test_uber_cash_is_used_every_month_and_others_are_not(client, auth_headers):
    card_id = _platinum(client, auth_headers)
    benefits = _by_name(client, auth_headers, card_id)
    uber = benefits["Uber Cash"]
    assert uber["amount_used"] == uber["benefit_amount"]
    assert benefits["Saks Credit"]["amount_used"] == 0

    state["today"] = date(2027, 1, 3)  # next month: a fresh period, deposited again
    uber = _by_name(client, auth_headers, card_id)["Uber Cash"]
    assert uber["period_start"] == "2027-01-01"
    assert uber["amount_used"] == uber["benefit_amount"]
    state["today"] = date(2026, 12, 8)


def test_template_sync_sets_the_flag_on_existing_cards(client, auth_headers, db_session):
    card_id = _platinum(client, auth_headers)
    db_session.query(CardBenefit).filter_by(card_id=card_id).update({"auto_deposited": False})
    from app.models.card import Card
    db_session.query(Card).filter_by(id=card_id).update({"template_version_id": "amex_plat_2021_1"})
    db_session.commit()

    sync_cards_to_templates(db_session)
    flags = {b.benefit_name: b.auto_deposited for b in db_session.query(CardBenefit).filter_by(card_id=card_id)}
    assert flags["Uber Cash"] is True
    assert flags["Saks Credit"] is False
