from datetime import date, timedelta

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.card import Card
from app.models.card_benefit import BenefitUsagePeriod, CardBenefit
from app.models.profile import Profile
from app.schemas.card_benefit import (
    CardBenefitCreate,
    CardBenefitUpdate,
    BenefitUsageUpdate,
    CardBenefitOut,
    BenefitSummaryItem,
    BenefitHistoryUpdate,
)
from app.utils.period_utils import get_current_period, period_end_for_start
from app.utils.timezone import get_today


# Days a card charge takes to post; a purchase later than this before the period end may miss the credit.
SAFE_BY_BUFFER_DAYS = 4


def _save_period(benefit: CardBenefit) -> None:
    """Keep the usage of the period being left, before it is reset. Adds to a
    row already there: a frequency change can leave one on the same start day."""
    if benefit.period_start is None or not benefit.amount_used:
        return
    _set_history(benefit, benefit.period_start, benefit.amount_used, add=True)


def _set_history(benefit: CardBenefit, period_start: date, amount_used: int, add: bool = False) -> None:
    for row in benefit.usage_periods:
        if row.period_start == period_start:
            row.amount_used = row.amount_used + amount_used if add else amount_used
            return
    benefit.usage_periods.append(BenefitUsagePeriod(period_start=period_start, amount_used=amount_used))


def _retry_rollover_race(db: Session, fn):
    """Two requests can roll the same period over at once (the dashboard loads
    benefits several times, a usage edit can land beside it); the second one's
    history insert hits the unique key. The first already saved the rollover,
    so roll back and run again on the fresh rows."""
    try:
        return fn()
    except IntegrityError:
        db.rollback()
        return fn()


def _used_this_year(benefit: CardBenefit, today: date) -> int:
    """Ended periods that started this year, plus the current one.
    shortcut: a period counts toward the year it starts in, so a cardiversary
    credit that opened last year counts there; split by days if that matters."""
    total = sum(r.amount_used for r in benefit.usage_periods if r.period_start.year == today.year)
    # The stored start, not today's period: a retired benefit never rolls over.
    if benefit.period_start and benefit.period_start.year == today.year:
        total += benefit.amount_used
    return total


class StalePeriodError(ValueError):
    """A usage write named a period that is no longer the benefit's current one."""


def _refresh_period(benefit: CardBenefit, card_open_date: date | None, today: date) -> None:
    _reanchor_period(benefit, card_open_date, today)
    # Deposited into the owner's own account by itself: used the moment it lands.
    if benefit.auto_deposited and not benefit.retired:
        benefit.amount_used = benefit.benefit_amount


def _reanchor_period(benefit: CardBenefit, card_open_date: date | None, today: date) -> None:
    """Re-anchor the benefit to the current period, resetting usage if it lapsed.

    `today` MUST be the user's timezone-local date. Using the server's date
    rolls the period over at UTC midnight, which for a Los Angeles user wipes
    March's amount_used at 17:00 on March 31.

    The comparison is `!=`, not `<`. A one-sided check only handles time moving
    forward; it silently does nothing when the *anchor* moves — editing a card's
    open_date backwards left period_start stranded in a period that no longer
    exists, so the API returned a period_start later than its own period_end and
    a monthly credit stopped resetting entirely.

    When re-anchoring, usage carries over if the old period overlaps the new one
    (the anchor shifted within the same window) and resets if it does not (a
    genuine rollover, or a move to an unrelated period).
    """
    if benefit.retired:
        return
    period_start, _ = get_current_period(
        benefit.frequency, benefit.reset_type, card_open_date, today
    )
    if benefit.period_start == period_start:
        return

    if benefit.period_start is not None:
        old_end = period_end_for_start(benefit.frequency, benefit.period_start)
        if old_end >= period_start:
            # Overlapping window — keep what the user recorded.
            benefit.period_start = period_start
            return

    _save_period(benefit)
    benefit.amount_used = 0
    benefit.period_start = period_start


def _benefit_to_out(benefit: CardBenefit, card_open_date: date | None, today: date | None = None) -> CardBenefitOut:
    """Convert model to response with computed fields."""
    if today is None:
        today = date.today()
    # Same `today` drives the period and the countdown; mixing a server-date
    # period with a user-date "today" produced "Resets Mar 31 · 0d left" on Apr 1.
    if benefit.retired and benefit.period_start:
        # A retired benefit never rolls over: report the period its amount belongs to.
        period_start = benefit.period_start
        # The period containing the stored start keeps the cardiversary anchor (Jan 31 -> Feb 28 ends Mar 30).
        _, period_end = get_current_period(benefit.frequency, benefit.reset_type, card_open_date, period_start)
    else:
        period_start, period_end = get_current_period(
            benefit.frequency, benefit.reset_type, card_open_date, today
        )
    days_until_reset = (period_end - today).days + 1 if period_end >= today else 0
    # Issuers match a credit on the post date, which trails the purchase by days.
    safe_by_date = (
        max(period_end - timedelta(days=SAFE_BY_BUFFER_DAYS), period_start, today)
        if period_end >= today and not benefit.retired else None
    )

    reset_label = _make_reset_label(period_end, benefit.reset_type)

    return CardBenefitOut(
        id=benefit.id,
        card_id=benefit.card_id,
        benefit_name=benefit.benefit_name,
        benefit_amount=benefit.benefit_amount,
        frequency=benefit.frequency,
        reset_type=benefit.reset_type,
        benefit_type=benefit.benefit_type,
        from_template=benefit.from_template,
        retired=benefit.retired,
        notes=benefit.notes,
        amount_used=benefit.amount_used,
        # Report the computed start, not the stored one: they agree after
        # _refresh_period, and this can never emit start > end.
        period_start=period_start,
        period_end=period_end,
        days_until_reset=days_until_reset,
        safe_by_date=safe_by_date,
        reset_label=reset_label,
        created_at=benefit.created_at,
        used_this_year=_used_this_year(benefit, today),
        usage_history=sorted(benefit.usage_periods, key=lambda r: r.period_start, reverse=True),
    )


def _make_reset_label(period_end: date, reset_type: str) -> str:
    label = f"Resets {period_end.strftime('%b %-d')}"
    if reset_type == "cardiversary":
        label += " (cardiversary)"
    return label


def list_benefits(db: Session, card: Card, user_id: int | None = None) -> list[CardBenefitOut]:
    return _retry_rollover_race(db, lambda: _list_benefits(db, card, user_id))


def _list_benefits(db: Session, card: Card, user_id: int | None) -> list[CardBenefitOut]:
    benefits = (
        db.query(CardBenefit).options(selectinload(CardBenefit.usage_periods))
        .filter(CardBenefit.card_id == card.id).all()
    )
    today = get_today(db, user_id)
    for b in benefits:
        _refresh_period(b, card.open_date, today)
    db.commit()
    return [_benefit_to_out(b, card.open_date, today) for b in benefits]


def create_benefit(db: Session, card: Card, data: CardBenefitCreate, user_id: int | None = None) -> CardBenefitOut:
    today = get_today(db, user_id)
    period_start, _ = get_current_period(
        data.frequency, data.reset_type, card.open_date, today
    )
    benefit = CardBenefit(
        card_id=card.id,
        benefit_name=data.benefit_name,
        benefit_amount=data.benefit_amount,
        frequency=data.frequency,
        reset_type=data.reset_type,
        benefit_type=data.benefit_type,
        notes=data.notes,
        amount_used=0,
        period_start=period_start,
    )
    db.add(benefit)
    db.commit()
    db.refresh(benefit)
    return _benefit_to_out(benefit, card.open_date, today)


def update_benefit(
    db: Session, benefit: CardBenefit, card: Card, data: CardBenefitUpdate, user_id: int | None = None
) -> CardBenefitOut:
    return _retry_rollover_race(db, lambda: _update_benefit(db, benefit, card, data, user_id))


def _update_benefit(
    db: Session, benefit: CardBenefit, card: Card, data: CardBenefitUpdate, user_id: int | None
) -> CardBenefitOut:
    today = get_today(db, user_id)
    update_data = data.model_dump(exclude_unset=True)
    old_frequency = benefit.frequency
    old_reset_type = benefit.reset_type
    for field, value in update_data.items():
        setattr(benefit, field, value)

    # The user has taken ownership: template sync must stop overwriting this.
    # Without it, every edit to a template-sourced credit was silently reverted
    # on the next version bump.
    if update_data:
        benefit.user_modified = True

    # Only reset tracking if frequency or reset_type actually changed
    if benefit.frequency != old_frequency or benefit.reset_type != old_reset_type:
        period_start, _ = get_current_period(
            benefit.frequency, benefit.reset_type, card.open_date, today
        )
        _save_period(benefit)
        benefit.period_start = period_start
        benefit.amount_used = 0

    db.commit()
    db.refresh(benefit)
    return _benefit_to_out(benefit, card.open_date, today)


def delete_benefit(db: Session, benefit: CardBenefit) -> None:
    db.delete(benefit)
    db.commit()


def set_usage_history(
    db: Session, benefit: CardBenefit, card: Card, data: BenefitHistoryUpdate, user_id: int | None = None
) -> CardBenefitOut:
    """Record what an earlier period used (for years tracked before history
    existed). The current period is edited through update_usage instead."""
    return _retry_rollover_race(db, lambda: _set_usage_history(db, benefit, card, data, user_id))


def _set_usage_history(
    db: Session, benefit: CardBenefit, card: Card, data: BenefitHistoryUpdate, user_id: int | None
) -> CardBenefitOut:
    today = get_today(db, user_id)
    _refresh_period(benefit, card.open_date, today)
    # An existing row is edited as is: rows saved before a frequency, reset or
    # open-date change keep their old start, which snapping would move.
    if any(r.period_start == data.period_start for r in benefit.usage_periods):
        _set_history(benefit, data.period_start, data.amount_used)
    else:
        if benefit.reset_type == "cardiversary" and card.open_date and data.period_start < card.open_date:
            raise ValueError("period_start is before the card's open date")
        current_start, _ = get_current_period(benefit.frequency, benefit.reset_type, card.open_date, today)
        # Any day inside a period means that period, so Nov 15 and Nov 1 share one row.
        period_start, _ = get_current_period(benefit.frequency, benefit.reset_type, card.open_date, data.period_start)
        # A retired benefit's stored period is its last: it counts as current, and nothing follows it.
        if benefit.retired and benefit.period_start:
            current_start = benefit.period_start
        if period_start >= current_start:
            raise ValueError("period_start must be before the current period")
        _set_history(benefit, period_start, data.amount_used)
    db.commit()
    db.refresh(benefit)
    return _benefit_to_out(benefit, card.open_date, today)


def update_usage(
    db: Session, benefit: CardBenefit, card: Card, data: BenefitUsageUpdate, user_id: int | None = None
) -> CardBenefitOut:
    return _retry_rollover_race(db, lambda: _update_usage(db, benefit, card, data, user_id))


def _update_usage(
    db: Session, benefit: CardBenefit, card: Card, data: BenefitUsageUpdate, user_id: int | None
) -> CardBenefitOut:
    today = get_today(db, user_id)
    _refresh_period(benefit, card.open_date, today)
    current = benefit.period_start
    if current is None:
        # A retired credit synced without a start reports today's period; check against that, then store it
        # so the year total counts the amount and later reads keep the same period.
        current, _ = get_current_period(benefit.frequency, benefit.reset_type, card.open_date, today)
    if data.period_start is not None and data.period_start != current:
        raise StalePeriodError("This credit started a new period. Reload the page to see it.")
    benefit.period_start = current
    benefit.amount_used = data.amount_used
    db.commit()
    db.refresh(benefit)
    return _benefit_to_out(benefit, card.open_date, today)


def populate_from_template(
    db: Session, card: Card, credits: list[dict], user_id: int | None = None
) -> list[CardBenefitOut]:
    """Bulk create benefits from template credit list, skipping duplicates by name."""
    existing_names = {
        b.benefit_name
        for b in db.query(CardBenefit).filter(CardBenefit.card_id == card.id).all()
    }
    today = get_today(db, user_id)
    results = []
    for credit in credits:
        if credit["name"] in existing_names:
            continue
        period_start, _ = get_current_period(
            credit["frequency"],
            credit.get("reset_type", "calendar"),
            card.open_date,
            today,
        )
        benefit = CardBenefit(
            card_id=card.id,
            benefit_name=credit["name"],
            benefit_amount=credit["amount"] * 100,  # template dollars -> cents
            frequency=credit["frequency"],
            reset_type=credit.get("reset_type", "calendar"),
            benefit_type=credit.get("benefit_type", "credit"),
            from_template=True,
            auto_deposited=bool(credit.get("auto_deposited", False)),
            amount_used=0,
            notes=credit.get("notes"),
            period_start=period_start,
        )
        db.add(benefit)
        results.append(benefit)
    db.commit()
    for b in results:
        db.refresh(b)
    return [_benefit_to_out(b, card.open_date, today) for b in results]


class UsageRefused(ValueError):
    """add_usage refused the write; `code` goes in the audit log, the message to the caller."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _dollars(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def add_usage(
    db: Session, benefit: CardBenefit, card: Card, delta: int, user_id: int | None,
    expected_period_start: date | None = None,
) -> tuple[int, int, date]:
    """Add `delta` cents to the current period in one UPDATE, so a bank sync or
    a page edit landing at the same time cannot lose it. Returns (before, after,
    period_start). Raises UsageRefused; the caller commits or rolls back."""
    today = get_today(db, user_id)
    _refresh_period(benefit, card.open_date, today)
    if benefit.period_start is None:
        benefit.period_start, _ = get_current_period(benefit.frequency, benefit.reset_type, card.open_date, today)
    db.flush()  # the rollover first, as update_usage does
    start = benefit.period_start
    if expected_period_start is not None and expected_period_start != start:
        raise UsageRefused(
            "stale_period",
            f"This credit reset on {start.isoformat()}. Ask the user which period they meant; "
            "earlier periods are edited in the web app.",
        )
    result = db.execute(
        update(CardBenefit)
        .where(
            CardBenefit.id == benefit.id,
            CardBenefit.period_start == start,
            CardBenefit.amount_used + delta >= 0,
            CardBenefit.amount_used + delta <= CardBenefit.benefit_amount,
        )
        .values(amount_used=CardBenefit.amount_used + delta)
        .execution_options(synchronize_session=False)
    )
    db.refresh(benefit)
    if result.rowcount != 1:
        if benefit.period_start != start:
            raise UsageRefused("stale_period", "This credit just reset. List the credits again.")
        if benefit.amount_used + delta < 0:
            raise UsageRefused("below_zero", "That would bring usage below $0.")
        raise UsageRefused(
            "over_amount",
            f"That would use {_dollars(benefit.amount_used + delta)} of a {_dollars(benefit.benefit_amount)} credit. "
            "Ask the user to check the amount or the credit.",
        )
    return benefit.amount_used - delta, benefit.amount_used, start


def list_all_benefits(
    db: Session, profile_id: int | None = None, user_id: int | None = None, include_inactive: bool = False
) -> list[BenefitSummaryItem]:
    """Return all non-retired benefits from active cards, with card/profile context.
    include_inactive adds closed cards and retired benefits, for year totals."""
    return _retry_rollover_race(db, lambda: _list_all_benefits(db, profile_id, user_id, include_inactive))


def _list_all_benefits(
    db: Session, profile_id: int | None, user_id: int | None, include_inactive: bool
) -> list[BenefitSummaryItem]:
    query = (
        db.query(CardBenefit, Card, Profile)
        .options(selectinload(CardBenefit.usage_periods))
        .join(Card, CardBenefit.card_id == Card.id)
        .join(Profile, Card.profile_id == Profile.id)
        .filter(Card.deleted_at == None)  # noqa: E711
    )
    if not include_inactive:
        query = query.filter(Card.status == "active").filter(CardBenefit.retired == False)  # noqa: E712
    if user_id is not None:
        query = query.filter(Profile.user_id == user_id)
    if profile_id is not None:
        query = query.filter(Card.profile_id == profile_id)

    rows = query.all()
    today = get_today(db, user_id)

    results = []
    for benefit, card, profile in rows:
        _refresh_period(benefit, card.open_date, today)
        out = _benefit_to_out(benefit, card.open_date, today)
        results.append(BenefitSummaryItem(
            # The card page reads history from the card's own list; this list stays small.
            **out.model_dump(exclude={"usage_history"}),
            card_name=card.card_name,
            issuer=card.issuer,
            last_digits=card.last_digits,
            template_id=card.template_id,
            card_image=card.card_image,
            profile_id=profile.id,
            profile_name=profile.name,
        ))
    db.commit()
    return results
