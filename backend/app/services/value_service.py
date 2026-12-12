"""Annual-fee earn-back: what a card returned in one fee year against its fee.

A fee year runs from an `annual_fee_posted` event to the next one (or to the
next fee anniversary when the next fee has not posted yet). Inside it:

- credits: statement credits whose benefit period starts in the window (facts);
- certificates: free nights / companion awards issued in the window and
  redeemed or still unexpired, at the owner's price or the published value snapshot;
- points: anniversary points issued in the window, at the program's cpp
  range from card_templates/_programs.yaml (estimates);
- signup bonus: only in the card's first fee year.

A card whose credits all reset on the calendar is judged per calendar year
instead (calendar_window): a fee year would see a Jan-Dec credit in two years.

The verdict uses the low end only, so "earned" never rests on an optimistic
valuation. Certificate rows are created lazily here from the card template.
"""
import math
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session, selectinload

from app.models.card import Card
from app.models.card_benefit import CardBenefit
from app.models.card_certificate import CardCertificate
from app.models.profile import Profile
from app.schemas.card_certificate import CardValueOut, CertificateOut, PointsItem
from app.services.benefit_service import _refresh_period, _retry_rollover_race
from app.services.card_service import _next_af_anniversary
from app.services.template_loader import get_programs, get_template
from app.utils.period_utils import period_end_for_start
from app.utils.timezone import get_today

# Signup bonus types that are dollars, not points (matches the frontend's MONEY_BONUS_TYPES).
# A posted fee may land this far from the approximate date it replaces (plaid_sync.FEE_MATCH_DAYS).
FEE_MOVE_DAYS = 45

MONEY_BONUS_TYPES = {"credit", "credits", "statement credit", "cashback", "cash back", "cash", "dollars", "$", "usd"}


def _fee_dollars(event, fallback: int | None) -> float:
    raw = (event.metadata_json or {}).get("annual_fee")
    try:
        v = abs(float(raw))
    except (TypeError, ValueError):
        v = math.nan
    return v if math.isfinite(v) else float(fallback or 0)


def _reset_dates(card: Card) -> list[date]:
    """Product changes that restarted the fee anniversary: product_change marks it in
    its metadata; older events count when a fee posted near the change date."""
    fee_dates = [e.event_date for e in card.events if e.event_type == "annual_fee_posted"]
    out = []
    for e in card.events:
        if e.event_type != "product_change":
            continue
        flag = (e.metadata_json or {}).get("reset_af_anniversary")
        near_fee = any(abs((d - e.event_date).days) <= FEE_MOVE_DAYS for d in fee_dates)
        if flag or (flag is None and near_fee):
            out.append(e.event_date)
    return sorted(out)


def _next_fee_date(card: Card, resets: list[date], fee_date: date) -> date:
    """The fee anniversary after the one `fee_date` belongs to: a posted fee can land
    up to FEE_MOVE_DAYS either side of its anniversary. After a product change that
    reset the anniversary, fees fall yearly on the change date. A fee far from every
    modeled anniversary means the issuer bills on its own cycle: a year after it."""
    if not _on_cycle(card, resets, fee_date):
        return fee_date + relativedelta(years=1)
    return _modeled_next(card, resets, fee_date)


def _on_cycle(card: Card, resets: list[date], d: date) -> bool:
    """d is within FEE_MOVE_DAYS of the opening, a reset, or a modeled anniversary."""
    near = lambda a: abs((a - d).days) <= FEE_MOVE_DAYS  # noqa: E731
    if (card.open_date and near(card.open_date)) or any(near(r) for r in resets):
        return True
    return near(_modeled_next(card, resets, d - relativedelta(years=1)))


def _modeled_next(card: Card, resets: list[date], fee_date: date) -> date:
    after = fee_date + timedelta(days=FEE_MOVE_DAYS)
    origin = max((d for d in resets if d <= after), default=None)
    if origin is None:
        return _next_af_anniversary(card.open_date, after)
    n = 1
    while origin + relativedelta(years=n) <= after:
        n += 1
    return origin + relativedelta(years=n)


def fee_window(card: Card, today: date, back: int = 0):
    """(start, end, start_event, is_first) of the fee year `back` years before the
    current one, or None when no fee has posted that far back. start_event is None
    for a fee year whose fee has no event yet: nothing creates approximate fee
    events as anniversaries pass, so an active card with an open date steps on
    from its last fee event by anniversary."""
    fees = sorted((e for e in card.events if e.event_type == "annual_fee_posted"), key=lambda e: e.event_date)
    past = [e for e in fees if e.event_date <= today]
    if not past:
        return None
    starts: list[tuple[date, object]] = [(e.event_date, e) for e in past]
    resets = _reset_dates(card)
    anchored = resets or (card.open_date and not card.open_date_estimated)
    if anchored and card.status == "active" and card.annual_fee:
        nxt = _next_fee_date(card, resets, starts[-1][0])
        while nxt <= today and not any(e.event_date > starts[-1][0] for e in fees):
            starts.append((nxt, None))
            nxt = _next_fee_date(card, resets, nxt)
    if len(starts) <= back:
        return None
    start, start_event = starts[-1 - back]
    later = [e.event_date for e in fees if e.event_date > start]
    if back > 0:
        end = starts[-back][0]
    elif later:
        end = later[0]
    elif card.open_date or resets:
        end = _next_fee_date(card, resets, start)
    else:
        end = start + relativedelta(years=1)
    # The earliest fee event, and only if it is the one charged at opening (it may have been deleted).
    is_first = start_event is fees[0] and (card.open_date is None or start <= card.open_date + timedelta(days=FEE_MOVE_DAYS))
    return start, end, start_event, is_first


def uses_calendar_year(card: Card) -> bool:
    """Every credit (retired ones included, as the credit sum includes them) resets on the calendar."""
    credits = [b for b in card.benefits if b.benefit_type == "credit"]
    return bool(credits) and all(b.reset_type == "calendar" for b in credits)


def _year_date(card: Card, resets, anchored, d: date) -> date:
    """The anniversary a fee posted on d belongs to (it lands within FEE_MOVE_DAYS of it), else d."""
    if not anchored:
        return d
    a = _modeled_next(card, resets, d - relativedelta(years=1))
    return a if abs((a - d).days) <= FEE_MOVE_DAYS else d


def calendar_window(card: Card, today: date, back: int = 0):
    """(start, end, fee_cents, is_first, fee_expected) of the calendar year `back` years before
    today's, or None for a year before the first fee. A posted fee (dated today or
    earlier) counts in the year of the anniversary it belongs to, so a December fee
    posted in January stays in December's year; each anniversary in the year with no
    fee yet adds card.annual_fee (stepped on as fee_window does, or yearly from the
    last posted fee without a real open date); refunds come off later."""
    fees = sorted((e for e in card.events if e.event_type == "annual_fee_posted" and e.event_date <= today),
                  key=lambda e: e.event_date)
    start, end = date(today.year - back, 1, 1), date(today.year - back + 1, 1, 1)
    resets = _reset_dates(card)
    anchored = resets or (card.open_date and not card.open_date_estimated)

    def year_date(d: date) -> date:
        return _year_date(card, resets, anchored, d)

    if not fees or year_date(fees[0].event_date) >= end:
        return None
    fee = sum(round(_fee_dollars(e, card.annual_fee) * 100) for e in fees if start <= year_date(e.event_date) < end)
    expected = False
    if card.status == "active" and card.annual_fee:
        # Without a real open date or reset, the next fee is a year after the last one posted.
        def step(d: date) -> date:
            return _next_fee_date(card, resets, d) if anchored else d + relativedelta(years=1)
        nxt = step(fees[-1].event_date)
        while nxt < end:
            if nxt >= start:
                fee += card.annual_fee * 100
                expected = True
            nxt = step(nxt)
    first = fees[0].event_date
    is_first = start <= year_date(first) < end and (card.open_date is None or first <= card.open_date + timedelta(days=FEE_MOVE_DAYS))
    return start, end, fee, is_first, expected


def _ensure(db: Session, card: Card, key: str, period_start: date, award, issued_on: date,
            tolerance_days: int = 0) -> None:
    key = key[:100]
    for c in card.certificates:
        if c.template_key != key or c.period_start is None:
            continue
        if c.period_start == period_start:
            return
        if abs((c.period_start - period_start).days) <= tolerance_days:
            # The fee year moved (a posted fee replaced an approximate one): re-key, don't duplicate.
            c.period_start = period_start
            if c.issued_estimated:
                c.issued_on = issued_on
                if c.expires_on and award.expires_months:
                    c.expires_on = issued_on + relativedelta(months=award.expires_months)
            return
    expires = issued_on + relativedelta(months=award.expires_months) if award.expires_months and award.kind != "points" else None
    card.certificates.append(CardCertificate(
        template_key=key,
        period_start=period_start,
        kind=award.kind,
        name=award.name,
        issued_on=issued_on,
        issued_estimated=True,
        expires_on=expires,
        value_cents=award.value * 100 if award.value is not None and award.kind != "points" else None,
        value_source=award.value_source,
        points=award.points,
        program=award.program,
    ))


def template_award_keys(card: Card) -> set[str]:
    """Certificate keys the card's current template would create."""
    tmpl = get_template(card.template_id) if card.template_id else None
    if not tmpl or not tmpl.benefits:
        return set()
    keys = {a.key or f"anniversary:{a.name}" for a in tmpl.benefits.anniversary_awards}
    keys |= {t.awards.key or f"threshold:{t.key or t.name}" for t in tmpl.benefits.spend_thresholds if t.awards}
    return {k[:100] for k in keys}


def ensure_certificates(db: Session, card: Card, today: date) -> None:
    """Create this fee year's anniversary awards and any spend-threshold awards
    earned, from the card's template. No backfill of earlier fee years."""
    tmpl = get_template(card.template_id) if card.template_id else None
    if not tmpl or not tmpl.benefits or card.status != "active" or card.open_date_estimated:
        return
    window = fee_window(card, today)
    # The first fee year starts at opening; anniversary awards begin on the first renewal.
    if window and not window[3]:
        start = window[0]
        for award in tmpl.benefits.anniversary_awards:
            key = (award.key or f"anniversary:{award.name}")[:100]
            for c in [c for c in card.certificates if c.template_key == key and c.period_start
                      and c.redeemed_on is None and c.issued_estimated]:
                target = _phantom(card, c.period_start, window)
                if target is None:
                    continue
                if any(o is not c and o.template_key == key and o.period_start
                       and abs((o.period_start - target).days) <= FEE_MOVE_DAYS for o in card.certificates):
                    card.certificates.remove(c)
                    continue
                c.period_start = target
                if c.expires_on and c.expires_on < today:
                    continue  # an expired row keeps its dates: it stays expired, never issued after it expired
                c.issued_on = target + timedelta(days=award.issue_delay_days)
                if c.expires_on and award.expires_months:
                    c.expires_on = c.issued_on + relativedelta(months=award.expires_months)
            _ensure(db, card, key, start, award,
                    start + timedelta(days=award.issue_delay_days), tolerance_days=FEE_MOVE_DAYS)

    thresholds = {(t.key or t.name): t for t in tmpl.benefits.spend_thresholds if t.awards}
    for b in card.benefits:
        if b.benefit_type != "spend_threshold" or b.benefit_amount <= 0:
            continue
        t = thresholds.get(b.template_key or b.benefit_name)
        if not t:
            continue
        key = t.awards.key or f"threshold:{t.key or t.name}"
        if b.period_start and b.amount_used >= b.benefit_amount:
            _ensure(db, card, key, b.period_start, t.awards, today)
        elif b.period_start:
            _drop_unearned(card, key, b.period_start)
        for r in b.usage_periods:
            if r.amount_used < b.benefit_amount:
                _drop_unearned(card, key, r.period_start)
                continue
            issued = period_end_for_start(b.frequency, r.period_start)
            months = t.awards.expires_months
            if months and issued + relativedelta(months=months) < today:
                continue  # long expired; not worth a row
            _ensure(db, card, key, r.period_start, t.awards, issued)


def _phantom(card: Card, p: date, window) -> date | None:
    """The fee-year start a certificate keyed at p belongs to, when p is no fee-year start
    (an older model keyed it at an anniversary the fee did not post on): the current fee
    year's start when p sits mid-way in it, or the nearer of two posted fees about a year
    apart (a late fee may land up to FEE_MOVE_DAYS past the window) when p is more than
    FEE_MOVE_DAYS from both. A fee year with no fee event leaves a two-year gap, so
    certificates from it stay where they are."""
    far = lambda d: abs((d - p).days) > FEE_MOVE_DAYS  # noqa: E731
    if window[0] < p < window[1] and far(window[0]):
        return window[0]
    fees = sorted(e.event_date for e in card.events if e.event_type == "annual_fee_posted")
    return next((min(a, b, key=lambda d: abs((d - p).days)) for a, b in zip(fees, fees[1:])
                 if a < p < b and (b - a).days <= 365 + 2 * FEE_MOVE_DAYS and far(a) and far(b)), None)


def _drop_unearned(card: Card, key: str, period_start: date) -> None:
    """Usage corrected below the threshold: drop the award it created, unless already used."""
    for c in [c for c in card.certificates if c.template_key == key[:100] and c.period_start == period_start
              and c.redeemed_on is None and c.issued_estimated]:
        card.certificates.remove(c)


def _cert_value(c: CardCertificate) -> int:
    return c.redeemed_value_cents if c.redeemed_value_cents is not None else (c.value_cents or 0)


def _points_item(name: str, points: int, program: str | None) -> PointsItem:
    p = (get_programs().get("programs") or {}).get(program or "")
    if not p:
        return PointsItem(name=name, points=points, program=program, program_name=None,
                          cpp_low=None, cpp_high=None, low_cents=None, high_cents=None)
    return PointsItem(
        name=name, points=points, program=program, program_name=p["name"],
        cpp_low=p["cpp_low"], cpp_high=p["cpp_high"],
        low_cents=round(points * p["cpp_low"]), high_cents=round(points * p["cpp_high"]),
    )


def compute_card_value(card: Card, today: date, back: int = 0) -> CardValueOut | None:
    calendar = uses_calendar_year(card)
    if calendar:
        window = calendar_window(card, today, back)
        if window is None:
            return None
        start, end, fee, is_first, fee_expected = window
    else:
        window = fee_window(card, today, back)
        if window is None:
            return None
        start, end, start_event, is_first = window
        fee = round(_fee_dollars(start_event, card.annual_fee) * 100) if start_event else (card.annual_fee or 0) * 100
        fee_expected = start_event is None

    def inside(d: date | None) -> bool:
        return d is not None and start <= d < end

    fee -= sum(round(_fee_dollars(e, 0) * 100) for e in card.events
               if e.event_type == "annual_fee_refund" and inside(e.event_date))
    fee = max(fee, 0)

    def overlaps(b: CardBenefit, period_start: date | None) -> bool:
        if calendar:  # calendar periods never straddle Jan 1
            return inside(period_start)
        # A credit period that straddles the fee date counts in both fee years: its usage date is unknown.
        return period_start is not None and period_start < end and period_end_for_start(b.frequency, period_start) >= start

    credits = 0
    for b in card.benefits:
        if b.benefit_type != "credit":
            continue
        credits += sum(r.amount_used for r in b.usage_periods if overlaps(b, r.period_start))
        if overlaps(b, b.period_start):
            credits += b.amount_used

    if calendar:
        # An anniversary award counts in its anniversary's year, as calendar_window places that fee:
        # a late-year night issued (or a fee posted) in January still belongs to the year before.
        resets = _reset_dates(card)
        anchored = resets or (card.open_date and not card.open_date_estimated)
        tmpl = get_template(card.template_id) if card.template_id else None
        anniversary = {(a.key or f"anniversary:{a.name}")[:100]
                       for a in tmpl.benefits.anniversary_awards} if tmpl and tmpl.benefits else set()

        def placed(c: CardCertificate) -> date:
            if c.template_key in anniversary and c.period_start:
                return _year_date(card, resets, anchored, c.period_start)
            return c.issued_on
    else:
        def placed(c: CardCertificate) -> date:
            return c.issued_on
    in_window = [c for c in card.certificates if inside(placed(c))]
    # Issued counts (owner's decision 2026-12-10); an unused one stops counting once it expires.
    redeemed = [c for c in in_window if c.kind != "points" and (
        c.redeemed_on is not None or (c.issued_on <= today and (c.expires_on is None or c.expires_on >= today)))]
    certs = sum(_cert_value(c) for c in redeemed)

    points_items = [_points_item(c.name, c.points, c.program)
                    for c in in_window if c.kind == "points" and c.points and c.issued_on <= today]

    signup_cash = 0
    if is_first and card.signup_bonus_earned and card.signup_bonus_amount:
        label = (card.signup_bonus_type or "points").strip()
        if label.lower() in MONEY_BONUS_TYPES:
            signup_cash = card.signup_bonus_amount * 100
        else:
            tmpl = get_template(card.template_id) if card.template_id else None
            points_items.append(_points_item(f"Signup bonus ({label})", card.signup_bonus_amount,
                                             tmpl.program if tmpl else None))

    points_low = sum(p.low_cents or 0 for p in points_items)
    points_high = sum(p.high_cents or 0 for p in points_items)
    realized = credits + certs + signup_cash
    if realized >= fee:
        verdict, short_by = "earned", 0
    elif realized + points_low >= fee:
        verdict, short_by = "earned_with_points", 0
    else:
        verdict, short_by = "short", fee - realized - points_low

    in_hand = [c for c in card.certificates
               if c.kind != "points" and c.redeemed_on is None and c.issued_on <= today
               and (c.expires_on is None or c.expires_on >= today)]
    expired_unused = [c for c in in_window
                      if c.kind != "points" and c.redeemed_on is None and c.expires_on is not None and c.expires_on < today]

    return CardValueOut(
        card_id=card.id,
        card_name=card.card_name,
        basis="calendar_year" if calendar else "fee_year",
        window_start=start,
        window_end=end,
        is_current=back == 0,
        days_left=max((end - today).days, 0),
        fee_cents=fee,
        fee_expected=fee_expected,
        credits_cents=credits,
        certificates_cents=certs,
        signup_cash_cents=signup_cash,
        points_low_cents=points_low,
        points_high_cents=points_high,
        realized_cents=realized,
        verdict=verdict,
        short_by_cents=short_by,
        redeemed=[CertificateOut.model_validate(c) for c in redeemed],
        points_items=points_items,
        in_hand=[CertificateOut.model_validate(c) for c in sorted(in_hand, key=lambda c: c.expires_on or date.max)],
        expired_unused=[CertificateOut.model_validate(c) for c in sorted(expired_unused, key=lambda c: c.expires_on)],
        programs_reviewed=get_programs().get("reviewed") or None,
    )


def _prepare(db: Session, card: Card, today: date) -> None:
    for b in card.benefits:
        _refresh_period(b, card.open_date, today)
    ensure_certificates(db, card, today)
    db.flush()


def card_value(db: Session, card: Card, user_id: int | None, back: int = 0) -> CardValueOut | None:
    today = get_today(db, user_id)

    def run():
        _prepare(db, card, today)
        out = compute_card_value(card, today, back)
        db.commit()
        return out

    return _retry_rollover_race(db, run)


def list_certificates(db: Session, card: Card, user_id: int | None) -> list[CardCertificate]:
    today = get_today(db, user_id)

    def run():
        _prepare(db, card, today)
        db.commit()
        return sorted(card.certificates, key=lambda c: c.issued_on, reverse=True)

    return _retry_rollover_race(db, run)


def _active_cards(db: Session, user_id: int, profile_id: int | None) -> list[Card]:
    query = (
        db.query(Card).join(Profile)
        .options(selectinload(Card.events), selectinload(Card.benefits).selectinload(CardBenefit.usage_periods), selectinload(Card.certificates))
        .filter(Profile.user_id == user_id, Card.deleted_at == None, Card.status == "active")  # noqa: E711
    )
    if profile_id is not None:
        query = query.filter(Card.profile_id == profile_id)
    return query.all()


def certificates_in_hand(db: Session, user_id: int, profile_id: int | None = None) -> list[CardCertificate]:
    """Issued, unused, unexpired certificates on every active card, soonest expiry first, whatever the card's fee."""
    today = get_today(db, user_id)
    cards = _active_cards(db, user_id, profile_id)

    def run():
        out = []
        for card in cards:
            _prepare(db, card, today)
            out += [c for c in card.certificates if c.kind != "points" and c.redeemed_on is None
                    and c.issued_on <= today and (c.expires_on is None or c.expires_on >= today)]
        db.commit()
        return sorted(out, key=lambda c: c.expires_on or date.max)

    return _retry_rollover_race(db, run)


def portfolio_values(db: Session, user_id: int, profile_id: int | None = None) -> list[CardValueOut]:
    """Current fee year of every active card that has one."""
    today = get_today(db, user_id)
    cards = _active_cards(db, user_id, profile_id)

    def run():
        out = []
        for card in cards:
            _prepare(db, card, today)
            v = compute_card_value(card, today)
            if v is not None and v.fee_cents > 0:
                out.append(v)
        db.commit()
        return out

    return _retry_rollover_race(db, run)
