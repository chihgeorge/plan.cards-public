from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class LinkTokenIn(BaseModel):
    profile_id: int
    item_id: int | None = None  # set: a token for Link update mode ("Reconnect")
    add_accounts: bool = False  # with item_id: also pick newly opened accounts ("Find new cards")


class LinkTokenOut(BaseModel):
    link_token: str


class ExchangeIn(BaseModel):
    profile_id: int
    public_token: str = Field(min_length=1, max_length=500)
    # From Plaid Link's onSuccess metadata; used to suggest templates.
    institution_name: str | None = Field(default=None, max_length=200)


class PlaidItemOut(BaseModel):
    """Never carries the access token."""

    id: int
    profile_id: int
    institution_name: str | None
    status: str
    last_synced_at: datetime | None
    created_at: datetime
    history_days: int | None = None  # None: connected before open-date estimates

    model_config = {"from_attributes": True}


class AccountSuggestion(BaseModel):
    kind: Literal["existing", "template"]
    card_id: int | None = None
    template_id: str | None = None
    name: str


class PlaidAccountOut(BaseModel):
    account_id: str
    name: str
    mask: str | None
    credit_limit: int | None
    linked_card_id: int | None
    suggestion: AccountSuggestion | None


class ItemAccountsOut(BaseModel):
    item: PlaidItemOut
    accounts: list[PlaidAccountOut]


class ImportRow(BaseModel):
    account_id: str = Field(min_length=1, max_length=100)
    action: Literal["link", "create"]
    card_id: int | None = None  # link
    template_id: str | None = None  # create; without one the account name is used
    open_date: date | None = None  # create; blank = estimated from the oldest transaction


class ImportIn(BaseModel):
    accounts: list[ImportRow] = Field(min_length=1, max_length=50)


class ImportResultRow(BaseModel):
    account_id: str
    card_id: int


class ReviewBenefit(BaseModel):
    id: int
    benefit_name: str


class ReviewItemOut(BaseModel):
    id: int
    card_id: int
    card_name: str
    name: str
    amount: int  # cents
    posted_date: date
    benefits: list[ReviewBenefit]


class AssignIn(BaseModel):
    benefit_id: int
