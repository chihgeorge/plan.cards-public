from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.bank_account import BankAccount
from app.models.profile import Profile
from app.models.user import User
from app.rate_limit import limiter
from app.routers.auth import require_auth
from app.schemas.bank_account import BankAccountCreate, BankAccountOut, BankAccountUpdate

router = APIRouter(prefix="/api/bank-accounts", tags=["bank-accounts"])

# Columns that cannot be NULL; an explicit null in an update means "unchanged".
_REQUIRED = {"bank", "account_name", "account_type", "status", "bonus_earned", "bonus_missed"}


def _normalize(account: BankAccount) -> None:
    """Dependent dates never outlive the state they describe."""
    if not account.bonus_earned:
        account.bonus_received_date = None
    if account.status == "open":
        account.close_date = None


def _owned_profile(db: Session, user: User, profile_id: int) -> Profile:
    profile = db.get(Profile, profile_id)
    if not profile or profile.user_id != user.id:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile


def _owned_account(db: Session, user: User, account_id: int) -> BankAccount:
    account = (
        db.query(BankAccount)
        .join(Profile, BankAccount.profile_id == Profile.id)
        .filter(BankAccount.id == account_id, Profile.user_id == user.id)
        .first()
    )
    if not account:
        raise HTTPException(status_code=404, detail="Bank account not found")
    return account


@router.get("", response_model=list[BankAccountOut])
def list_bank_accounts(
    profile_id: int | None = Query(None),
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
):
    q = (
        db.query(BankAccount)
        .join(Profile, BankAccount.profile_id == Profile.id)
        .filter(Profile.user_id == user.id)
    )
    if profile_id is not None:
        q = q.filter(BankAccount.profile_id == profile_id)
    return q.order_by(BankAccount.bank, BankAccount.account_name, BankAccount.id).all()


@router.post("", response_model=BankAccountOut, status_code=201)
@limiter.limit("30/minute")
def create_bank_account(request: Request, data: BankAccountCreate, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    _owned_profile(db, user, data.profile_id)
    account = BankAccount(**data.model_dump())
    _normalize(account)
    db.add(account)
    db.commit()
    db.refresh(account)
    return account


@router.put("/{account_id}", response_model=BankAccountOut)
@limiter.limit("30/minute")
def update_bank_account(
    request: Request,
    account_id: int,
    data: BankAccountUpdate,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
):
    account = _owned_account(db, user, account_id)
    fields = data.model_dump(exclude_unset=True)
    for field, value in fields.items():
        if value is None and field in _REQUIRED:
            continue
        setattr(account, field, value)
    # Same rule as card bonuses: earned and missed can't both be true.
    if fields.get("bonus_earned"):
        account.bonus_missed = False
    elif fields.get("bonus_missed"):
        account.bonus_earned = False
    _normalize(account)
    db.commit()
    db.refresh(account)
    return account


@router.delete("/{account_id}", status_code=204)
@limiter.limit("30/minute")
def delete_bank_account(request: Request, account_id: int, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    account = _owned_account(db, user, account_id)
    db.delete(account)
    db.commit()
