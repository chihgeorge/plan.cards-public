# TODOS

Open work, grouped by component and sorted by priority (P0 first).
Item format: `~/.claude/skills/gstack/review/TODOS-format.md` (local gstack install).

Items marked "Idea from perks-reminder" come from a review of https://github.com/lifan-builds/perks-reminder (commit `d6c2c07`). That project is AGPL-3.0-only with extra attribution terms, and plan.cards is MIT, so take the idea only: write the code yourself and verify any card data against the issuer. Do not copy its code, catalog data, regex lists or usage-guide text.

## Backend

### Slow-posting merchants for the safe-by date

**What:** Add an optional `slow_posting: true` to template credits and use a 7-day posting buffer for them instead of 4.

**Why:** The safe-by date uses one 4-day buffer for every credit. Some merchants post later, so their last safe day is earlier.

**Context:** `SAFE_BY_BUFFER_DAYS` and `_benefit_to_out` in `backend/app/services/benefit_service.py`; the template field goes in `card_templates/TEMPLATE_REFERENCE.yaml` and the template schema, and the benefit needs to carry it (template lookup or a column). Build the merchant list from real posting delays, not guesses.

**Effort:** S
**Priority:** P2
**Depends on:** None

### Credits that arrive by themselves count as used

**What:** A per-benefit "used automatically" switch: each period starts fully used, and the credit is left out of `list_unused_credits` and the reminders.

**Why:** Uber Cash and similar credits land in the account on their own. Listing them as unused makes Claude remind the owner about money he already has.

**Context:** Decided in the Claude connector eng review (D12, docs/designs/duet-mcp-connector.md, local-only). Touches `card_benefits` (a column and migration), `benefit_service._refresh_period` (start the period at the full amount), the benefit editor and `mcp_server.list_unused_credits`.

**Effort:** S
**Priority:** P2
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

### Harden the benefit rollover against concurrent requests

**What:** Make rollover safe for every caller: retry (or upsert) in Plaid review assign, the daily sync's apply/reverse and template sync, retry more than once, and stop two rollovers from adding the same usage twice to an existing history row (conditional update on `card_benefits.period_start`).

**Why:** A rollover can insert a `benefit_usage_periods` row under `UNIQUE(benefit_id, period_start)`. Only the `benefit_service` entry points retry once. Plaid assign can return 500, the daily sync can skip a bank for the day, and the rare double add silently inflates the year total.

**Context:** `_retry_rollover_race` and `_save_period` in `backend/app/services/benefit_service.py`; callers `routers/plaid.py` (assign), `services/plaid_sync.py` (`apply_credit`, `reverse`, `sync_all`), `services/template_sync.py`. The owner skipped these in the 1.12.0.0 review as rare.

**Effort:** M
**Priority:** P3
**Depends on:** None

### Split cardiversary credits across calendar years

**What:** Count a cardiversary period's usage toward the calendar year it was recorded in (or split by days), instead of the year the period starts in.

**Why:** "Credits Used" counts a period toward the year it starts in, so a cardiversary credit that began last year adds nothing to this year's tile, even for usage recorded this year.

**Context:** `_used_this_year` in `backend/app/services/benefit_service.py` (comment marks it as a shortcut). The owner accepted this as a known rule for 1.12.0.0. Usage is stored per period, not per date, so an exact split needs a date on each usage change.

**Effort:** M
**Priority:** P3
**Depends on:** None

## Claude connector

### Write tool: record_credit_usage

**What:** Add the connector's write tool, `record_credit_usage`, so Claude can log a credit as used. It needs `benefit_service.add_usage` (an atomic add with an `expected_period_start` check), an atomic `apply_credit` for bank sync, idempotency keys, and a cap of 20 writes per grant per day (local date). Until it lands, refuse `write: true` on `POST /api/mcp-auth/personal-tokens`, so no token carries `credits:write` with no tool behind it.

**Why:** The connector is read-only today. Without the atomic add, a write from Claude racing a bank-sync credit or a page edit could lose usage.

**Context:** Deferred from plan: docs/designs/duet-mcp-connector.md (local-only), slice 2. Tests the plan asks for: the write-path refusals (over the amount, below zero, another user's benefit, an unshared profile, a stale period, the 21st write), a concurrency test, and an `apply_credit` interleave test.

**Effort:** M
**Priority:** P1
**Depends on:** MCP audit log

### MCP audit log and recent writes

**What:** Migration 2, `mcp_audit_log`: one row per write attempt, refused ones included, written in a second transaction after a rollback (a savepoint). Show recent writes in the Connected apps section.

**Why:** The daily cap counts these rows, and the owner needs to see what Claude changed.

**Context:** Deferred from plan: docs/designs/duet-mcp-connector.md (local-only), sections 5.2 and 7.3.

**Effort:** S
**Priority:** P1
**Depends on:** None

### Clean up expired MCP tokens

**What:** Delete expired `mcp_grants` rows lazily when a token is issued, and in the Docker `_template_reload_loop` cleanup block.

**Why:** Expired grants are refused but stay in the table forever.

**Context:** Deferred from plan: docs/designs/duet-mcp-connector.md (local-only), slice 4. Vercel has no background loop, so the lazy path is the one that runs there.

**Effort:** S
**Priority:** P1
**Depends on:** None

## Annual-fee earn-back

### Keep expired certificates expired when a fee date shifts

**What:** In `_ensure`, skip re-dating an estimated certificate whose `expires_on` has already passed when a posted fee moves its fee year by up to 45 days.

**Why:** The re-key resets `issued_on` and `expires_on` from the new date, so an expired free night could count toward the earn-back again. The phantom-row move already keeps an expired row's dates; `_ensure` does not.

**Context:** `backend/app/services/value_service.py` `_ensure` (the `tolerance_days` branch); pass `today` in. Found in pre-landing review of the fee-anchor fix; hard to reach today because the move puts rows exactly on the fee date.

**Effort:** XS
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

### Atmos Ascent companion fare as an award

**What:** Add the Atmos Ascent $99 companion fare to `card_templates/boa/atmos_ascent/card.yaml` as a spend-threshold award with no value.

**Why:** The plan lists it; the template's threshold has no `awards:` yet, so it never appears as a certificate.

**Context:** Follow the Atmos Summit template's `awards:` block; leave `value_cents` empty because the fare has no published value. Deferred from plan: docs/designs/fee-valuation.md (local-only design doc).

**Effort:** XS
**Priority:** P1
**Depends on:** None

**Completed:** 2026-12-10 (version stamped at merge)

### Show the expected fee before it posts

**What:** When the current fee year has no fee event yet, show the fee as expected from `card.annual_fee` instead of counting it as posted.

**Why:** The plan separates expected from posted fees; today a made-up fee year uses the card's fee with no label.

**Context:** `fee_window` returns `start_event=None` for such years; surface that as a flag on `CardValueOut` and label it in the UI. Deferred from plan: docs/designs/fee-valuation.md (local-only design doc).

**Effort:** S
**Priority:** P1
**Depends on:** None

**Completed:** 2026-12-10 (version stamped at merge)

### Note certificates that expired unused

**What:** Mark certificates whose `expires_on` passed with no `redeemed_on` as expired unused, and show them in the fee year's breakdown.

**Why:** The plan asked for an `expired_unused` state so a lost award is visible; today it just drops out of "Not used yet".

**Context:** `compute_card_value` in `backend/app/services/value_service.py` (the `in_hand` filter), `fee-value-section.tsx`. Deferred from plan: docs/designs/fee-valuation.md (local-only design doc).

**Effort:** S
**Priority:** P1
**Depends on:** None

**Completed:** 2026-12-10 (version stamped at merge)

### Late-posting delay on Chase anniversary awards

**What:** Set `issue_delay_days: 56` on the Hyatt and Ritz-Carlton anniversary awards.

**Why:** Chase posts these certificates weeks after the anniversary; the estimated issue date is early without it. The plan calls this optional.

**Context:** The field already works in `ensure_certificates`; only the two templates need the line. Deferred from plan: docs/designs/fee-valuation.md (local-only design doc).

**Effort:** XS
**Priority:** P1
**Depends on:** None

**Completed:** 2026-12-10 (version stamped at merge)

### Alert for certificates expiring within 30 days

**What:** Add a certificate alert type to the Alerts widget for unused certificates whose `expires_on` is within 30 days.

**Why:** A free night that expires unused is lost value, and today it only shows inside the card's earn-back section.

**Context:** `backend/app/routers/alerts.py` (dismiss key pattern `type-cardId-date`), `card_certificates.expires_on`, `frontend/src/components/dashboard/alerts-widget.tsx`. Deferred from plan: docs/designs/fee-valuation.md (local-only design doc).

**Effort:** S
**Priority:** P1
**Depends on:** None

**Completed:** 2026-12-10 (version stamped at merge)

### Unused credits ending soon in the alerts widget

**What:** Add a `credit` alert type to `alerts-widget.tsx` for credits whose current period ends within 10 days with usage below the amount.

**Why:** Alerts cover spend deadlines, fees, upgrades and retention only. An expiring credit appears only inside the credits widget, so it is easy to miss.

**Context:** Idea from perks-reminder (`packages/core/src/services/wallet-summary-service.ts`), and the same rule is already specified in docs/designs/reminders-and-bank-sync.md, Phase 1 section 1 (the email digest, not built yet). Reuse `days_until_reset` and usage from `/api/benefits`; dismiss keys follow the existing `type-cardId-date` pattern in `backend/app/routers/alerts.py`. When the email digest is built, move the effective-usage decision out of `_refresh_period` into the shared helper the design describes.

**Effort:** S
**Priority:** P1
**Depends on:** None (better with "Safe-by date for statement credits")

**Completed:** 2026-12-09 (version stamped at merge)

### Safe-by date for statement credits

**What:** Return a `safe_by_date` on each benefit (period end minus a posting buffer: 4 days by default, 7 for slow-posting merchants, never before today or the period start) and show it in the credits widget as the last day to charge.

**Why:** Issuers match statement credits on the post date, which trails the purchase by days. A charge on the last day of the period can post in the next one and miss the credit.

**Context:** Idea from perks-reminder (`computeSafeByDateForCycleEnd` in `packages/core/src/ics/expiring-ics.ts`). Touches `backend/app/services/benefit_service.py` (`_benefit_to_out`), `CardBenefitOut` in `backend/app/schemas/`, `frontend/src/components/dashboard/credits-widget.tsx`, and a new optional template field `slow_posting: true` on credits (`card_templates/TEMPLATE_REFERENCE.yaml` and the template schema). Build the slow-posting merchant list ourselves.

**Effort:** S
**Priority:** P1
**Depends on:** None
**Completed:** 2026-12-09 (version stamped at merge)

### Take a reversed Plaid credit out of an earlier period's history

**What:** When `plaid_sync.reverse` reverses a credit whose period already rolled over, lower the matching `benefit_usage_periods` row (`period_start == applied_period_start`) by `applied_amount`, not below 0.

**Why:** Since 1.12.0.0 a period's usage is kept in history at rollover. Reversal only touches the current period, so a credit the bank took back stays in "Credits Used" and "Net vs fees".

**Context:** `backend/app/services/plaid_sync.py` around line 151 (the `benefit.period_start == row.applied_period_start` branch). Found in the 1.12.0.0 pre-landing review. Add a test beside the existing reversal tests in `backend/tests/`.

**Effort:** S
**Priority:** P2
**Depends on:** None
**Completed:** 2026-12-08 (version stamped at merge)

### Put benefit history in the per-profile JSON export

Each benefit in the profile JSON export now carries its `usage_periods` (dollars), and import recreates every row, so "Credits Used this year" survives an override import or a move to another instance. Merge import brings history only for cards it adds.

**Completed:** 2026-12-08 (version stamped at merge)

### Close the edge cases in the card page's usage history editor

A usage save now sends the period the page showed and gets 409 after a reset. A retired credit reports its stored period and refuses history after it. `GET /api/benefits` leaves out `usage_history`.

**Completed:** v1.13.2.0 (2026-12-09)

### Year-end rescue banner

From Nov 1, the Credits widget lists every unused credit whose period ends on Dec 31, grouped by monthly, quarterly, half-year and annual, with the total left and the days remaining. Each credit opens its card. It does not use a safe-by date yet; that item is still open.

**Completed:** v1.11.0.0 (2026-12-07)

### Test bank sync against Plaid's sandbox

Connect, import, daily sync, login required, reconnect and disconnect all ran against the real sandbox, plus the Plaid Link screen in a browser. The fee and credit rules ran on real sandbox transactions, but Plaid's sandbox only creates custom transactions on a checking account, so a credit posted to a credit card account was not seen. The walk-through also found issuer names matching inside other words ("platypus bank" contained "us bank"), now fixed.

**Completed:** v1.7.0.0 (2026-12-03)

### Remove Plaid Items at Plaid when a connection is dropped

Disconnect, profile delete and failed exchanges now call Plaid `/item/remove`; a concurrent exchange returns 409. There is no hard user delete (admins deactivate users), so no Plaid call is needed there.

**Completed:** v1.7.0.0 (2026-12-03)

## Dev workflow

### Pin Python to the CI version

**What:** Add `.python-version` with `3.12`, the version `ci.yaml` uses.

**Why:** This Mac runs Python 3.14 and CI runs 3.12; local and CI results can differ (other projects lost time to Node 26 locally vs 22 in CI).

**Effort:** S
**Priority:** P3
**Depends on:** None

### Daily live check of the hosted instance

**What:** If a hosted instance has a public URL, a daily scheduled job that loads it and calls one API route, and fails if either is down.

**Why:** hitster_online's host was gone for 5 days before anyone noticed; checks that run only after a deploy miss an outage between deploys.

**Effort:** S
**Priority:** P3
**Depends on:** A public URL

### Delete the local branch whose remote is gone

**What:** `git fetch -p`, then delete the branch `git branch -vv` marks `gone`; turn on "Automatically delete head branches".

**Effort:** S
**Priority:** P4
**Depends on:** None
