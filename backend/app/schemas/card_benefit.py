from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

BenefitFrequency = Literal["monthly", "quarterly", "semi_annual", "annual"]
BenefitResetType = Literal["calendar", "cardiversary"]
BenefitType = Literal["credit", "spend_threshold"]


# benefit_amount / amount_used are cents. The cap (99,999,999 cents = $999,999.99)
# fits a 32-bit Integer column on Postgres.
class CardBenefitCreate(BaseModel):
    benefit_name: str = Field(min_length=1, max_length=100)
    benefit_amount: int = Field(gt=0, le=99_999_999)
    frequency: BenefitFrequency
    reset_type: BenefitResetType = "calendar"
    benefit_type: BenefitType = "credit"
    notes: str | None = Field(default=None, max_length=1000)


class CardBenefitUpdate(BaseModel):
    benefit_name: str | None = Field(default=None, min_length=1, max_length=100)
    benefit_amount: int | None = Field(default=None, gt=0, le=99_999_999)
    frequency: BenefitFrequency | None = None
    reset_type: BenefitResetType | None = None
    benefit_type: BenefitType | None = None
    notes: str | None = Field(default=None, max_length=1000)


class BenefitUsageUpdate(BaseModel):
    amount_used: int = Field(ge=0, le=99_999_999)
    # The period the client showed; a page left open past a reset gets 409, not a write to the new period.
    period_start: date | None = None


class BenefitHistoryUpdate(BaseModel):
    """What an earlier period used. Replaces that period's row; for periods that
    ended before history was kept, one row may hold their combined total."""
    period_start: date
    amount_used: int = Field(ge=0, le=99_999_999)


class BenefitPeriodOut(BaseModel):
    period_start: date
    amount_used: int

    model_config = {"from_attributes": True}


class CardBenefitOut(BaseModel):
    id: int
    card_id: int
    benefit_name: str
    benefit_amount: int
    frequency: str
    reset_type: str
    benefit_type: str = "credit"
    from_template: bool = False
    retired: bool = False
    notes: str | None = None
    amount_used: int
    period_start: date | None
    period_end: date | None = None
    days_until_reset: int | None = None
    # Last day to charge so the purchase posts inside the period.
    safe_by_date: date | None = None
    reset_label: str | None = None
    created_at: datetime
    # cents: ended periods that started this calendar year plus the current one
    used_this_year: int = 0
    # Ended periods, newest first. The current period is amount_used above.
    usage_history: list[BenefitPeriodOut] = []

    model_config = {"from_attributes": True}


class BenefitSummaryItem(CardBenefitOut):
    """Benefit with card/profile context for the dashboard summary."""
    card_name: str
    issuer: str
    last_digits: str | None = None
    template_id: str | None = None
    card_image: str | None = None
    profile_id: int
    profile_name: str
