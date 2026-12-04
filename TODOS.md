# TODOS

Open work, grouped by component and sorted by priority (P0 first).
Item format: `~/.claude/skills/gstack/review/TODOS-format.md` (local gstack install).

## Backend

### Add transaction_patterns to the owner's card templates

**What:** Fill `transaction_patterns` on the statement credits of the card templates the owner holds, so bank sync applies them without a trip through the review list.

**Why:** The sync matches owner rules first, then template patterns. No template sets patterns yet, so every first credit lands in review.

**Context:** Deferred from plan: docs/designs/reminders-and-bank-sync.md (Next Step 11). Patterns are normalized like statement names (lowercase, punctuation and digit words dropped). Needs real statement lines from the owner's banks.

**Effort:** S
**Priority:** P1
**Depends on:** None

### Update a credit rule when its statement name is assigned to another benefit

**What:** In `review_assign`, when a `plaid_credit_rules` row already exists for the card and statement name, point it at the newly chosen benefit instead of leaving it.

**Why:** Assigning a name once saves a rule. If the same name later comes back to the review list (a reconnect's first sync, say) and the owner picks a different benefit, the old rule stays and future matching credits keep counting toward the old benefit.

**Context:** `backend/app/routers/plaid.py` `review_assign`. Raised by the outside review in the final review round while shipping bank sync; the owner chose PR note plus this TODO.

**Effort:** S
**Priority:** P2
**Depends on:** None

### Keep annual fee charges whose amount doesn't match the card

**What:** When a charge's statement line says "annual fee" but the amount is more than $1 away from the card's fee (or the card has none), record it for the owner to confirm instead of dropping it.

**Why:** The sync drops it and moves its cursor past it, so a fee raise the card doesn't know about is never recorded.

**Context:** `backend/app/services/plaid_sync.py` `_is_fee` and `_add`; `test_fee_with_the_wrong_amount_is_not_a_fee` pins today's behavior. The review list only assigns credits, so a fee needs its own confirm step. Raised by the red-team review while shipping bank sync; the owner chose this TODO.

**Effort:** M
**Priority:** P2
**Depends on:** None

### Round imported benefit amounts to exact cents

**What:** Convert imported benefit dollar amounts to cents with `Decimal` and half-up rounding, or reject more than two decimal places.

**Why:** Profile import multiplies the float by 100 and calls `round()`, so a hand-edited file with `1.005` becomes 100 cents instead of 101.

**Context:** `backend/app/services/export_import.py`, the two `round(... * 100)` calls in the benefit loop. Our own export never writes more than two decimals, so only hand-edited files hit this, and the error is at most 1 cent. Raised by the outside review while shipping v1.5.0.0; the owner chose to fix it in a follow-up PR.

**Effort:** S
**Priority:** P3
**Depends on:** None

## Completed

### Test bank sync against Plaid's sandbox

Connect, import, daily sync, login required, reconnect and disconnect all ran against the real sandbox, plus the Plaid Link screen in a browser. The fee and credit rules ran on real sandbox transactions, but Plaid's sandbox only creates custom transactions on a checking account, so a credit posted to a credit card account was not seen. The walk-through also found issuer names matching inside other words ("platypus bank" contained "us bank"), now fixed.

**Completed:** v1.7.0.0 (2026-12-03)

### Remove Plaid Items at Plaid when a connection is dropped

Disconnect, profile delete and failed exchanges now call Plaid `/item/remove`; a concurrent exchange returns 409. There is no hard user delete (admins deactivate users), so no Plaid call is needed there.

**Completed:** v1.7.0.0 (2026-12-03)
