from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ExportEvent(BaseModel):
    original_id: int | None = None
    event_type: Literal["opened", "closed", "product_change", "annual_fee_posted", "annual_fee_refund", "retention_offer", "reopened", "other"]
    event_date: date
    description: str | None = None
    metadata_json: dict | None = None


class ExportUsagePeriod(BaseModel):
    period_start: date
    amount_used: float = Field(ge=0, le=999_999.99, allow_inf_nan=False)  # dollars


class ExportBenefit(BaseModel):
    benefit_name: str
    # Dollars in the file (cents in the DB), so pre-cents exports import unchanged.
    benefit_amount: float = Field(le=999_999.99, allow_inf_nan=False)
    frequency: Literal["monthly", "quarterly", "semi_annual", "annual"]
    reset_type: Literal["calendar", "cardiversary"] = "calendar"
    from_template: bool = False
    # Round-tripped so an export/import doesn't silently strip the protections
    # that stop template sync from overwriting a user's edits or stranding
    # their tracked usage.
    template_key: str | None = None
    user_modified: bool = False
    retired: bool = False
    notes: str | None = None
    amount_used: float = Field(default=0, ge=0, le=999_999.99, allow_inf_nan=False)
    benefit_type: Literal["credit", "spend_threshold"] = "credit"
    period_start: date | None = None
    # Earlier periods' usage. Absent in files written before 1.12.x: imports empty.
    usage_periods: list[ExportUsagePeriod] = Field(default=[], max_length=500)

    @field_validator("usage_periods")
    @classmethod
    def unique_period_starts(cls, v: list[ExportUsagePeriod]) -> list[ExportUsagePeriod]:
        starts = [p.period_start for p in v]
        if len(starts) != len(set(starts)):
            raise ValueError("usage_periods has the same period_start twice")
        return v


class ExportCertificate(BaseModel):
    # Dollars in the file, like benefits.
    template_key: str | None = Field(default=None, max_length=100)
    period_start: date | None = None
    kind: Literal["free_night", "companion", "points"]
    name: str = Field(max_length=200)
    issued_on: date
    issued_estimated: bool = True
    expires_on: date | None = None
    value: float | None = Field(default=None, ge=0, le=999_999.99, allow_inf_nan=False)
    value_source: str | None = Field(default=None, max_length=200)
    points: int | None = Field(default=None, ge=0, le=100_000_000)
    program: str | None = Field(default=None, max_length=40)
    redeemed_on: date | None = None
    redeemed_value: float | None = Field(default=None, ge=0, le=999_999.99, allow_inf_nan=False)
    notes: str | None = None


class ExportBonus(BaseModel):
    bonus_source: Literal["signup", "upgrade", "retention"] = "upgrade"
    event_id: int | None = None
    bonus_amount: int | None = Field(default=None, gt=0, le=99_999_999)
    bonus_credit_amount: int | None = Field(default=None, gt=0, le=99_999_999)
    bonus_type: str | None = None
    bonus_earned: bool = False
    bonus_missed: bool = False
    spend_requirement: int | None = Field(default=None, gt=0, le=99_999_999)
    spend_deadline: date | None = None
    spend_reminder_enabled: bool = False
    spend_reminder_notes: str | None = None
    description: str | None = None


class ExportBonusCategory(BaseModel):
    category: str = Field(max_length=200)
    multiplier: str = Field(max_length=50)
    portal_only: bool = False
    cap: int | None = Field(default=None, gt=0, le=99_999_999)
    from_template: bool = False


class ExportCard(BaseModel):
    template_id: str | None = None
    template_version_id: str | None = None
    template_version_pinned: bool = False
    card_image: str | None = None
    card_name: str = Field(max_length=200)
    last_digits: str | None = None
    issuer: str = Field(max_length=100)
    network: str | None = Field(default=None, max_length=50)
    card_type: Literal["personal", "business"] = "personal"
    status: Literal["active", "closed"] = "active"
    open_date: date | None = None
    close_date: date | None = None
    annual_fee: int | None = Field(default=None, ge=0, le=99_999_999)
    annual_fee_date: date | None = None
    annual_fee_user_modified: bool = False
    credit_limit: int | None = Field(default=None, ge=0, le=99_999_999)
    custom_notes: str | None = Field(default=None, max_length=5000)
    custom_tags: list[str] | None = None
    spend_reminder_enabled: bool = False
    spend_requirement: int | None = Field(default=None, ge=0, le=99_999_999)
    spend_deadline: date | None = None
    spend_reminder_notes: str | None = Field(default=None, max_length=1000)
    signup_bonus_amount: int | None = Field(default=None, ge=0, le=99_999_999)
    signup_bonus_type: str | None = None
    signup_bonus_earned: bool = False
    # Bounded like `profiles` and `cards` are: without a cap, one card can carry
    # an unbounded number of rows through validation and into a flush-per-row
    # insert loop.
    events: list[ExportEvent] = Field(default=[], max_length=2000)
    benefits: list[ExportBenefit] = Field(default=[], max_length=200)
    bonuses: list[ExportBonus] = Field(default=[], max_length=200)
    bonus_categories: list[ExportBonusCategory] = Field(default=[], max_length=200)
    certificates: list[ExportCertificate] = Field(default=[], max_length=500)


class ExportProfile(BaseModel):
    name: str
    cards: list[ExportCard] = Field(default=[], max_length=5000)


class ExportData(BaseModel):
    version: int = 1
    exported_at: datetime
    profiles: list[ExportProfile] = Field(default=[], max_length=100)
    settings: dict[str, str] | None = None

    @field_validator("version")
    @classmethod
    def check_version(cls, v: int) -> int:
        if v != 1:
            raise ValueError(f"Unsupported export version {v}; this app supports version 1")
        return v


class ImportResult(BaseModel):
    profiles_imported: int = 0
    cards_imported: int = 0
    events_imported: int = 0
    benefits_imported: int = 0
    bonuses_imported: int = 0
    bonus_categories_imported: int = 0
    cards_skipped: int = 0
    # Override mode recreates cards, which would destroy their stored details —
    # those are never in the export file, so they could not be restored from it.
    # They are carried across and re-attached instead; this reports how many.
    card_secrets_preserved: int = 0
