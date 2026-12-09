# CreditCardTracker

## Project Overview
Docker self-hosted credit card lifecycle tracker. Tracks openings, closings, product changes, benefits, annual fee dates, and issuer application rules like Chase 5/24. Also tracks per-profile bank accounts and their opening bonuses.

## Tech Stack
- **Frontend**: Next.js (App Router) + TypeScript + Tailwind CSS + shadcn/ui
- **Backend**: Python FastAPI + SQLAlchemy; SQLite by default, Postgres for the hosted deployment
- **Card Templates**: Community-contributed YAML files in `card_templates/`
- **Deployment**: Docker Compose

## Key Commands
- `docker compose up --build` — run the full stack
- Backend dev: `cd backend && pip install -r requirements-dev.txt && uvicorn app.main:app --reload`
- Frontend dev: `cd frontend && bun install && bun run dev`
- Backend tests: `cd backend && CARD_TEMPLATES_DIR=../card_templates DATABASE_URL=sqlite:///test.db RATE_LIMIT_ENABLED=false pytest tests/ -v`
- Frontend tests: `cd frontend && bun run test` (vitest + Testing Library, jsdom; test files sit next to the code as `*.test.ts` or `*.test.tsx`)

## Project Structure
- `backend/app/` — FastAPI application
  - `routers/` — auth, cards, card_secrets, events, profiles, benefits, bonuses, bonus_categories, templates, settings, setup, admin, oauth, users, alerts, bank_accounts, plaid, cron
  - `models/` — SQLAlchemy models (card, profile, user, oauth_provider, oauth_account, etc.)
  - `schemas/` — Pydantic request/response schemas
  - `services/` — Business logic (card_service, auth_service, oauth_service, etc.)
  - `utils/` — Timezone handling, period utilities
- `frontend/src/` — Next.js application (App Router, components, lib, hooks)
- `card_templates/<issuer>/<card>.yaml` — community YAML card templates
- `deploy/` — backend-only Compose stack and Caddyfile for the cloud VM (README "Deploy to the cloud")
- `changelog.d/` — one release-note fragment per PR, folded into `CHANGELOG.md` by the stamp on the PR branch before the merge (`changelog.d/README.md`)
- `scripts/` — `check_fragment.py` (CI `changelog` job) and its tests `test_fragments.py`

## Architecture Notes
- Card templates are YAML files loaded at backend startup, served via API
- Product changes update the card's `template_id` and create a `product_change` event
- 5/24 counts only personal cards opened in last 24 months per profile
- Auth: 4 modes (open → single_password → multi_user → multi_user_oauth), configured via setup wizard on first run. Modes can only be upgraded, never downgraded.
- OAuth state stored in DB (`oauth_states` table), not in-memory
- Rate limiting on auth endpoints via slowapi (disabled in tests via `RATE_LIMIT_ENABLED=false`)
- Card details vault (optional): full PAN, security code, cardholder and billing postcode in `card_secrets`, AES-256-GCM with AAD bound to `(table, column, card_id)`. Key is HKDF-derived from `/data/.encryption_key` — the same file OAuth secrets use, but a separate key. Plaintext leaves the server only from `POST /api/card-secrets/{id}/reveal`; it is never on `CardOut` and never in the JSON export.
- Bank accounts: `bank_accounts` table (migration `d1a7c3e9f042`), one row per account with its opening bonus stored inline, `profile_id` FK with `ON DELETE CASCADE`. API is `GET/POST /api/bank-accounts` and `PUT/DELETE /api/bank-accounts/{id}`; the page is `/bank-accounts`. Bank accounts are not in the per-profile JSON export, only in the full database backup.
- Plaid bank sync: tables `plaid_items`, `plaid_transactions` (the idempotency ledger) and `plaid_credit_rules`, plus `cards.plaid_account_id` (unique) and `cards.plaid_item_id` (no FK), from migrations `b7e4f1c9a2d8` and `c3d9a5e8f217`, plus `plaid_items.history_days` / `history_complete_at` and `cards.open_date_estimated` from `e4b7d2a9c610`; soft-deleting a card clears both. On only when `PLAID_CLIENT_ID`, `PLAID_SECRET` and `PLAID_ENV` (`sandbox` or `production`) are all set and the auth mode is not open; exposed as `plaid_enabled` on `GET /api/auth/mode`. Routes under `/api/plaid` are admin-only and 404 while off: link-token (with `item_id` for Link update mode), exchange, items, items/{id}/accounts, items/{id}/import, items/{id}/reconnected, `DELETE` items/{id} (disconnect), review, review/{id}/assign, review/{id}/dismiss. Disconnect and profile delete call Plaid `/item/remove` first (`plaid_service.disconnect_item`); a Plaid error keeps the row. `services/plaid_service.py` calls Plaid with plain httpx (no SDK). The access token is encrypted with the card vault key (AAD bound to table, column, row id and Plaid item id) and is never returned, logged or exported.
- Daily bank sync: `services/plaid_sync.py`. `GET /api/cron/plaid-sync` needs `Authorization: Bearer $CRON_SECRET` (404 otherwise, and exempt from `PROXY_SECRET`); Vercel Cron calls it from `backend/vercel.json`, Docker runs `python -m app.services.plaid_sync`. Fees replace approximate `annual_fee_posted` events within 30 days and re-anchor via `card_service._maybe_anchor_af_date`; only statement lines containing "credit" auto-apply (owner rules, then template `transaction_patterns`); every other credit goes to the review list. While a connection's history is still loading (`history_complete_at` NULL; new Items request `plaid_service.HISTORY_DAYS` = 730 days, `history_days` NULL means a pre-1.8.0 Item with 90), credits from the last 90 days go to review and older ones are recorded as ignored. Each sync in that state logs one warning with Plaid's `transactions_update_status` and the count of new transactions, so a connection stuck in history mode shows up in the server log; an open date estimate failure is logged at warning too. When Plaid reports `HISTORICAL_UPDATE_COMPLETE`, `plaid_sync.estimate_open_dates` fills blank open dates from each account's oldest transaction (skipped within 30 days of the history's start, and for the account holding the Item's oldest transaction) and sets `open_date_estimated`; a Plaid error leaves `history_complete_at` NULL so the next sync retries. Import with a blank open date is refused only for Items without `history_days`, and estimates immediately when the history is already complete. An estimate counts toward 5/24 but builds no fee events until `update_card` receives `open_date`, which clears the flag. A Plaid "modified" transaction keeps the owner's earlier assign or dismiss. Reversal deletes the fee event or takes back the credit, but never touches a benefit period that already rolled over and does not restore approximate fee events the fee replaced. Disconnect also clears `plaid_account_id` on the profile's cards whose `plaid_item_id` is NULL (1.6.0 links the migration could not assign). `plaid_needs_sign_in` on `GET /api/auth/mode` is true when keys are set but the auth mode is open.
- Benefit amounts: `card_benefits.benefit_amount` and `amount_used` are integer cents in the DB and the API (migration `a4c9e2b7d153`; frontend `formatCents` / `parseDollarsToCents` in `frontend/src/lib/utils.ts`). Card templates stay whole dollars (×100 on populate and sync), and the per-profile JSON export writes dollars.
- Benefit usage history: `benefit_usage_periods` table (migration `a8f3c1d6e925`), one row per benefit and `period_start` (unique) with the cents that period used, `benefit_id` FK with `ON DELETE CASCADE`. `benefit_service._save_period` writes it whenever a period resets (rollover, frequency or reset-type change, template sync); a unique-key race between two rollovers is rolled back and retried. `used_this_year` on `CardBenefitOut` sums the rows that started this calendar year plus the current period. `usage_history` on `CardBenefitOut` lists the ended periods newest first; the card page's `BenefitHistory` (`frontend/src/components/card-detail/benefit-history.tsx`) shows and edits them, saving the current period through `/usage` and ended ones through `/history`. `PUT /api/cards/{card_id}/benefits/{benefit_id}/history` edits an existing row in place when `period_start` matches it exactly. A new date gets 400 if it is before the card's open date on a cardiversary credit; otherwise it is snapped to the start of the period that contains it, and gets 400 if that period is the current one or later, or is a retired benefit's own stored period. `GET /api/benefits?include_inactive=true` adds closed cards and retired benefits, which the Portfolio Overview's credits-used tile uses. History is not in the per-profile JSON export, only in the full database backup.
- SQLite DB persisted via Docker volume at `/data/cards.db`. **Backups do not contain `/data/.encryption_key`** — restoring onto a fresh volume leaves card details, OAuth secrets and Plaid access tokens undecryptable.
- Cloud deployment (README "Deploy to the cloud"): frontend on Vercel, backend on a VM via `deploy/docker-compose.yaml` + `deploy/Caddyfile` (its `.env` is `deploy/.env`). `frontend/src/middleware.ts` proxies `/api` with an `X-Proxy-Secret` header when `BACKEND_PROXY_SECRET` is set; Caddy answers 404 without it. With the variable unset (Docker Compose, dev) the middleware does nothing.
- Hosted deployment (README "Deploy for friends and family"): frontend and backend both on Vercel (`backend/vercel.json`), data in hosted Postgres. `DATABASE_URL` may be `postgres://`/`postgresql://` (`backend/app/database.py` routes it to psycopg 3). A new Postgres database is built from the models and stamped at head, because the migration chain is SQLite batch rebuilds; **migrations written from now on must run on both SQLite and Postgres**. CI job `backend-postgres` runs the suite on Postgres (`TEST_DATABASE_URL`; SQLite-only tests carry `@sqlite_only`).
- Hosted-deployment switches, all environment variables: `ENCRYPTION_KEY` (Fernet key in place of `/data/.encryption_key`), `PROXY_SECRET` (the app itself returns 404 without the `X-Proxy-Secret` header, as Caddy does on the VM), `OWNER_EMAIL` (OAuth mode: the first account, the admin, must be this provider-verified email), `SETUP_TOKEN` (`POST /api/setup/complete` returns 403 unless the body's `setup_token` matches; `setup_token_required` on `GET /api/setup/status` makes the wizard ask for it), `CARD_VAULT_ENABLED=false` (card-secrets routes 404, Card details UI hidden; exposed as `card_vault_enabled` on `GET /api/auth/mode`).
- Invite list: `system_config` key `invited_emails`, edited in the admin panel (`PUT /api/admin/config`). With registration off, an OAuth sign-in whose provider-verified email is on the list may still create its account.
- UI language (frontend only): `frontend/src/lib/i18n.ts`, English or `zh-TW`, saved in `localStorage` key `locale`. The English text is the key: components use `t("...")` from `useT()`, code outside React uses `tNow("...")`, and constants are marked with `msg("...")` and translated at render. Translations live in `frontend/src/lib/locales/zh-TW/<area>.ts`; `frontend/src/lib/i18n.test.ts` fails when a string passed to `t`/`tNow`/`msg` has no zh-TW entry or a translation changes its `{placeholders}`. `formatDate` follows the chosen language. Card, benefit and issuer names and server messages are not translated.
- Versioning (`.gstack/ship-policy.json`, `queue_mode: stamp-at-merge`): a PR never edits `VERSION` or the `## ` sections of `CHANGELOG.md` by hand; it adds `changelog.d/<branch-slug>.md`, with `bump: minor|major` front matter only when it raises more than PATCH (no line means patch; `micro` is refused because the policy floor is patch; table in `changelog.d/README.md`). Flow: fragment, then `/gstack-ship` restamps the branch (`gstack-restamp --next` folds the fragments into `VERSION` and a new CHANGELOG section), then CI, then `/land-and-deploy`. CI job `changelog` (`scripts/check_fragment.py`, tests `python3 -m unittest scripts/test_fragments.py`) accepts an unstamped fragment PR or an exact stamp, judging the PR head from `HEAD_SHA` because pull_request runs check out the merge ref.
- Runtime API URL injection via `/__env.js` for non-localhost Docker deployments. The Docker entrypoint overwrites `frontend/public/__env.js` at container start; Vercel and `next dev` serve the committed empty default.

## Skill routing

When the user's request matches an available skill, invoke it via the Skill tool. Route only to skills in the session's available-skills list; answer directly for quick questions or small scoped edits.

Key routing rules:
- Product ideas/brainstorming → invoke /office-hours
- QA/testing site behavior → invoke /qa
- Code review/diff check → invoke /review
- Ship/deploy/PR → invoke /ship

Do not suggest or auto-invoke other gstack skills: they run when the user types them, or when a running skill hands off to them (`gstack-config set proactive all` routes every skill).
