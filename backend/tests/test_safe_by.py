"""safe_by_date: the last day to charge so a purchase posts inside the credit's period."""
from datetime import date

import pytest

from app.models.card_benefit import CardBenefit

state = {"today": date(2026, 12, 8)}


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr("app.services.benefit_service.get_today", lambda db, user_id=None: state["today"])


def _monthly(client, h):
    profile = client.post("/api/profiles", json={"name": "Safe by"}, headers=h).json()
    card = client.post("/api/cards", json={
        "profile_id": profile["id"], "card_name": "Test Card", "issuer": "Test", "open_date": "2024-01-15",
    }, headers=h).json()
    client.post(f"/api/cards/{card['id']}/benefits", json={
        "benefit_name": "Dining Credit", "benefit_amount": 1000, "frequency": "monthly"}, headers=h)
    return card["id"]


def _read(client, h, card_id):
    return client.get(f"/api/cards/{card_id}/benefits", headers=h).json()[0]


def test_safe_by_is_four_days_before_the_period_end(client, auth_headers):
    state["today"] = date(2026, 12, 8)
    b = _read(client, auth_headers, _monthly(client, auth_headers))
    assert (b["period_end"], b["safe_by_date"]) == ("2026-12-31", "2026-12-27")


def test_safe_by_is_never_before_today(client, auth_headers):
    state["today"] = date(2026, 12, 30)
    b = _read(client, auth_headers, _monthly(client, auth_headers))
    assert b["safe_by_date"] == "2026-12-30"


def test_retired_credit_has_no_safe_by(client, auth_headers, db_session):
    state["today"] = date(2026, 12, 8)
    card_id = _monthly(client, auth_headers)
    db_session.query(CardBenefit).filter_by(card_id=card_id).update({"retired": True})
    db_session.commit()
    assert _read(client, auth_headers, card_id)["safe_by_date"] is None
