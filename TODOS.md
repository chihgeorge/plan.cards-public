# TODOS

Open work, grouped by component and sorted by priority (P0 first).
Item format: `~/.claude/skills/gstack/review/TODOS-format.md` (local gstack install).

## Backend

### Remove Plaid Items at Plaid when a connection is dropped

**What:** Add `plaid_service.remove_item` (Plaid `/item/remove`) and call it from a disconnect route, before profile and user deletion, and on every `/api/plaid/exchange` failure after the token exchange (duplicate item, `IntegrityError` from two exchanges at once, encryption failure). Turn that `IntegrityError` into a 409.

**Why:** Today those paths drop the only copy of the access token while the Item stays live and billed at Plaid, and two exchanges for the same item at once return a 500. Production Plaid keys must stay off until this lands.

**Context:** `backend/app/routers/plaid.py` `exchange()`, `backend/app/routers/profiles.py` delete, the admin user delete. Flagged as blocking in the final review of v1.6.0.0; the owner accepted the risk to ship and fix it with design T5 (D14). Plan: `docs/designs/reminders-and-bank-sync.md` (local-only).

**Effort:** M
**Priority:** P1
**Depends on:** None

### Test the Plaid connect flow against Plaid's sandbox

**What:** Run link-token, exchange and accounts/get against Plaid sandbox credentials and confirm the import screen data.

**Why:** v1.6.0.0 was tested only with a simulated Plaid (`plaid_service._post` faked), so real response shapes and errors are unverified.

**Context:** Deferred from plan: `docs/designs/reminders-and-bank-sync.md` (local-only), design T6. Needs sandbox keys in the server environment, never in the repository.

**Effort:** S
**Priority:** P1
**Depends on:** Sandbox keys from the owner

### Round imported benefit amounts to exact cents

**What:** Convert imported benefit dollar amounts to cents with `Decimal` and half-up rounding, or reject more than two decimal places.

**Why:** Profile import multiplies the float by 100 and calls `round()`, so a hand-edited file with `1.005` becomes 100 cents instead of 101.

**Context:** `backend/app/services/export_import.py`, the two `round(... * 100)` calls in the benefit loop. Our own export never writes more than two decimals, so only hand-edited files hit this, and the error is at most 1 cent. Raised by the outside review while shipping v1.5.0.0; the owner chose to fix it in a follow-up PR.

**Effort:** S
**Priority:** P3
**Depends on:** None

## Completed
