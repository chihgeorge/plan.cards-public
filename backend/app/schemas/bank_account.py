from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

AccountType = Literal["checking", "savings", "brokerage", "other"]
AccountStatus = Literal["open", "closed"]


class _BankAccountFields(BaseModel):
    last_digits: str | None = Field(default=None, pattern=r"^\d{1,5}$")
    open_date: date | None = None
    close_date: date | None = None
    monthly_fee: int | None = Field(default=None, ge=0, le=99_999)
    fee_waiver_notes: str | None = Field(default=None, max_length=1000)
    bonus_amount: int | None = Field(default=None, gt=0, le=99_999_999)
    bonus_requirement: str | None = Field(default=None, max_length=1000)
    bonus_deadline: date | None = None
    bonus_received_date: date | None = None
    earliest_close_date: date | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_earned_missed(self):
        if getattr(self, "bonus_earned", None) is True and getattr(self, "bonus_missed", None) is True:
            raise ValueError("bonus_earned and bonus_missed cannot both be true")
        return self


class BankAccountCreate(_BankAccountFields):
    profile_id: int
    bank: str = Field(min_length=1, max_length=100)
    account_name: str = Field(min_length=1, max_length=200)
    account_type: AccountType = "checking"
    status: AccountStatus = "open"
    bonus_earned: bool = False
    bonus_missed: bool = False


class BankAccountUpdate(_BankAccountFields):
    bank: str | None = Field(default=None, min_length=1, max_length=100)
    account_name: str | None = Field(default=None, min_length=1, max_length=200)
    account_type: AccountType | None = None
    status: AccountStatus | None = None
    bonus_earned: bool | None = None
    bonus_missed: bool | None = None


class BankAccountOut(BaseModel):
    id: int
    profile_id: int
    bank: str
    account_name: str
    account_type: str
    last_digits: str | None
    status: str
    open_date: date | None
    close_date: date | None
    monthly_fee: int | None
    fee_waiver_notes: str | None
    bonus_amount: int | None
    bonus_requirement: str | None
    bonus_deadline: date | None
    bonus_earned: bool
    bonus_missed: bool
    bonus_received_date: date | None
    earliest_close_date: date | None
    notes: str | None
    created_at: datetime

    model_config = {"from_attributes": True}
