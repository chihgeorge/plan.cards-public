from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

CertificateKind = Literal["free_night", "companion", "points"]


class CertificateCreate(BaseModel):
    kind: CertificateKind = "free_night"
    name: str = Field(min_length=1, max_length=200)
    issued_on: date
    expires_on: date | None = None
    value_cents: int | None = Field(default=None, ge=0, le=99_999_999)
    points: int | None = Field(default=None, ge=0, le=100_000_000)
    program: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=2000)


class CertificateUpdate(BaseModel):
    """Only the fields sent change; send redeemed_on: null to mark a certificate unused again."""
    name: str | None = Field(default=None, min_length=1, max_length=200)
    issued_on: date | None = None
    expires_on: date | None = None
    value_cents: int | None = Field(default=None, ge=0, le=99_999_999)
    redeemed_on: date | None = None
    redeemed_value_cents: int | None = Field(default=None, ge=0, le=99_999_999)
    notes: str | None = Field(default=None, max_length=2000)


class CertificateOut(BaseModel):
    id: int
    card_id: int
    template_key: str | None
    period_start: date | None
    kind: str
    name: str
    issued_on: date
    issued_estimated: bool
    expires_on: date | None
    value_cents: int | None
    value_source: str | None
    points: int | None
    program: str | None
    redeemed_on: date | None
    redeemed_value_cents: int | None
    notes: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class PointsItem(BaseModel):
    name: str
    points: int
    program: str | None
    program_name: str | None
    cpp_low: float | None
    cpp_high: float | None
    low_cents: int | None   # None when the program has no valuation
    high_cents: int | None


class CardValueOut(BaseModel):
    """One card's annual-fee earn-back for one fee year [window_start, window_end).
    Cents throughout. realized = credits + certificates (redeemed, or issued and unexpired) + cash signup bonus
    (facts, certificates at their published or entered value); points are estimates."""
    card_id: int
    card_name: str
    # calendar_year when every credit on the card resets on the calendar (value_service.uses_calendar_year).
    basis: Literal["fee_year", "calendar_year"]
    window_start: date
    window_end: date
    is_current: bool
    days_left: int
    fee_cents: int
    # Part or all of fee_cents is card.annual_fee for an anniversary with no fee event yet.
    fee_expected: bool
    credits_cents: int
    certificates_cents: int
    signup_cash_cents: int
    points_low_cents: int
    points_high_cents: int
    realized_cents: int
    verdict: Literal["earned", "earned_with_points", "short"]
    short_by_cents: int
    redeemed: list[CertificateOut]
    points_items: list[PointsItem]
    in_hand: list[CertificateOut]
    # Issued in this window, never used, past expires_on: lost value, not counted in realized.
    expired_unused: list[CertificateOut]
    programs_reviewed: str | None
