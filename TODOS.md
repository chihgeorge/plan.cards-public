# TODOS

Open work, grouped by component and sorted by priority (P0 first).
Item format: `~/.claude/skills/gstack/review/TODOS-format.md` (local gstack install).

Items marked "Idea from perks-reminder" come from a review of https://github.com/lifan-builds/perks-reminder (commit `d6c2c07`). That project is AGPL-3.0-only with extra attribution terms, and plan.cards is MIT, so take the idea only: write the code yourself and verify any card data against the issuer. Do not copy its code, catalog data, regex lists or usage-guide text.

## Dashboard

### Year-end rescue banner

**What:** From Nov 1 to Dec 31, show a dashboard banner that lists the unused credits whose period ends on Dec 31, grouped as December, Oct–Dec quarter, Jul–Dec half and calendar year, with the total left to use.

**Why:** Calendar-reset credits from every frequency expire together on Dec 31. One list makes the year-end push visible instead of spread across cards.

**Context:** Idea from perks-reminder (`packages/core/src/ics/year-end-rescue.ts`). Frontend only: filter what `/api/benefits` already returns (`reset_type = calendar`, `period_end` on Dec 31, usage below `benefit_amount`) and group by `frequency`. New component under `frontend/src/components/dashboard/`, zh-TW strings in `frontend/src/lib/locales/zh-TW/`. Use the safe-by date when that item lands.

**Effort:** S
**Priority:** P1
**Depends on:** None (better with "Safe-by date for statement credits")

### Unused credits ending soon in the alerts widget

**What:** Add a `credit` alert type to `alerts-widget.tsx` for credits whose current period ends within 10 days with usage below the amount.

**Why:** Alerts cover spend deadlines, fees, upgrades and retention only. An expiring credit appears only inside the credits widget, so it is easy to miss.

**Context:** Idea from perks-reminder (`packages/core/src/services/wallet-summary-service.ts`), and the same rule is already specified in docs/designs/reminders-and-bank-sync.md, Phase 1 section 1 (the email digest, not built yet). Reuse `days_until_reset` and usage from `/api/benefits`; dismiss keys follow the existing `type-cardId-date` pattern in `backend/app/routers/alerts.py`. When the email digest is built, move the effective-usage decision out of `_refresh_period` into the shared helper the design describes.

**Effort:** S
**Priority:** P1
**Depends on:** None (better with "Safe-by date for statement credits")

## Backend

### Safe-by date for statement credits

**What:** Return a `safe_by_date` on each benefit (period end minus a posting buffer: 4 days by default, 7 for slow-posting merchants, never before today or the period start) and show it in the credits widget as the last day to charge.

**Why:** Issuers match statement credits on the post date, which trails the purchase by days. A charge on the last day of the period can post in the next one and miss the credit.

**Context:** Idea from perks-reminder (`computeSafeByDateForCycleEnd` in `packages/core/src/ics/expiring-ics.ts`). Touches `backend/app/services/benefit_service.py` (`_benefit_to_out`), `CardBenefitOut` in `backend/app/schemas/`, `frontend/src/components/dashboard/credits-widget.tsx`, and a new optional template field `slow_posting: true` on credits (`card_templates/TEMPLATE_REFERENCE.yaml` and the template schema). Build the slow-posting merchant list ourselves.

**Effort:** S
**Priority:** P1
**Depends on:** None

### Add transaction_patterns to the owner's card templates

**What:** Fill `transaction_patterns` on the statement credits of the card templates the owner holds, so bank sync applies them without a trip through the review list.

**Why:** The sync matches owner rules first, then template patterns. No template sets patterns yet, so every first credit lands in review.

**Context:** Deferred from plan: docs/designs/reminders-and-bank-sync.md (Next Step 11). Patterns are normalized like statement names (lowercase, punctuation and digit words dropped). Needs real statement lines from the owner's banks. perks-reminder's `CREDIT_FAMILY_RULES` (`packages/core/src/reconciler/credit-families.ts`) shows which merchant credits need patterns (Saks, Lululemon, Dunkin, Resy/Tock and others); write the patterns from real statement lines, not from that list.

**Effort:** S
**Priority:** P1
**Depends on:** None

### Per-benefit tracking mode: track, auto-claim, ignore

**What:** Add a `tracking_mode` to `card_benefits` (`track` default, `auto_claim`, `ignore`). Auto-claim starts each new period fully used; ignore hides the benefit from the credits widget, alerts and totals.

**Why:** Today a credit that posts by itself has to be marked every period, and one the owner never uses can only be deleted, which template sync may undo.

**Context:** Idea from perks-reminder (`packages/core/src/cycles/benefit-tracking-modes.ts`). Needs a migration that runs on SQLite and Postgres, the rollover in `_refresh_period` (`backend/app/services/benefit_service.py`), template sync keeping the field, an Ignored view in `credits-widget.tsx`, and a rule for Plaid: bank sync should not add usage to an auto-claim benefit (double count) and should skip ignored ones.

**Effort:** M
**Priority:** P2
**Depends on:** None

### Multi-year credits (Global Entry / TSA PreCheck every 4 years)

**What:** Support a 48-month frequency so the 4-year airport-screening credits become trackable credits instead of text in `notes:`.

**Why:** These are real credits on several templates (Chase Sapphire Reserve, Sapphire Reserve for Business, United Quest, the two BoA cards, HSBC Elite) but reset logic cannot see them.

**Context:** Deferred in `card_templates/AUDIT_2026_08.md` section 1. Cycle math for long spans in perks-reminder: `packages/core/src/cycles/cycle-engine.ts`. Touches `period_length_months` in `backend/app/utils/period_utils.py`, the template schema and `TEMPLATE_REFERENCE.yaml`, labels in `frontend/src/lib/benefit-utils.ts`, then the templates. Start with cardiversary resets only; the anchor for a 4-year credit is not the same everywhere.

**Effort:** M
**Priority:** P2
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

### Private iCal feed of credit deadlines

**What:** A per-user secret URL (`GET /api/calendar/{token}.ics`, token resettable) with all-day events for credit safe-by dates, annual fee dates and 5/24 drop-offs, each with a reminder alarm.

**Why:** plan.cards has no outbound channel yet; a calendar subscription reaches the phone without SMTP.

**Context:** Idea from perks-reminder (`packages/core/src/ics/expiring-ics.ts`: RFC 5545, two VALARMs per event). docs/designs/reminders-and-bank-sync.md lists this as Approach A and chose email instead; the known downside still applies: calendars refresh every 12 to 24 hours and cannot drop a credit once it is used. Build only if the email digest stays unbuilt or someone asks for it.

**Effort:** M
**Priority:** P3
**Depends on:** "Safe-by date for statement credits"

### Round imported benefit amounts to exact cents

**What:** Convert imported benefit dollar amounts to cents with `Decimal` and half-up rounding, or reject more than two decimal places.

**Why:** Profile import multiplies the float by 100 and calls `round()`, so a hand-edited file with `1.005` becomes 100 cents instead of 101.

**Context:** `backend/app/services/export_import.py`, the two `round(... * 100)` calls in the benefit loop. Our own export never writes more than two decimals, so only hand-edited files hit this, and the error is at most 1 cent. Raised by the outside review while shipping v1.5.0.0; the owner chose to fix it in a follow-up PR.

**Effort:** S
**Priority:** P3
**Depends on:** None

## Card templates

### Source and verification fields, plus a freshness check

**What:** Add optional `source_url`, `last_verified` and `upcoming_changes` (effective date, summary, new fee or amount) to templates, and a script that flags stale verification, changes due soon, and "through MM/DD/YYYY" offers past their date.

**Why:** Template accuracy is checked by hand in one-off audits (`card_templates/AUDIT_2026_08.md`). Nothing records where a number came from or when it was last checked, and dated changes wait in audit notes.

**Context:** Idea from perks-reminder (`packages/core/src/catalog/lifecycle.ts`, `packages/core/src/catalog/freshness.ts`, `scripts/audit-catalog-freshness.ts`). Document the fields in `TEMPLATE_REFERENCE.yaml`, accept them in the backend template schema (not stored in the DB), put the script under `tools/` and run it in CI as a warning. Filling 403 templates is separate work; fill values from issuer pages, not from perks-reminder's catalog.

**Effort:** M
**Priority:** P2
**Depends on:** None

### Cross-check template amounts against perks-reminder's catalog

**What:** One-off: compare annual fees and credit amounts for cards both catalogs cover, list the differences, and confirm each one on the issuer's site before changing a template.

**Why:** A second independent catalog is a cheap way to find wrong numbers in ours.

**Context:** perks-reminder has 88 cards and 376 credits (`packages/core/src/catalog/static-catalog.ts`, `american-express-card-catalog.ts`). Keep the comparison script out of the repo, and never paste its values in: AGPL data, and it splits some credits differently (fixed-month windows), so entries do not always map one to one.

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
