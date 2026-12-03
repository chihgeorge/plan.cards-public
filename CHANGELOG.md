# Changelog

All notable changes to this fork are recorded here. Versions use four parts,
`MAJOR.MINOR.PATCH.MICRO`, read from the `VERSION` file at the repository root.
`/ship` bumps the version and moves the `## [Unreleased]` notes under the new
heading.

## [1.5.0.0] - 2026-12-02

### Changed
- Benefit credits keep their cents. You can now enter amounts like $7.50 for a benefit or for what you have used, in the card's Benefits section and the dashboard Credits widget, and they show with cents everywhere. An amount with more than two decimal places is refused.
- Existing benefit amounts are converted automatically on the first start after the upgrade. Values above $999,999 are lowered to $999,999, the new maximum.
- The JSON export still writes benefit amounts in dollars (now with cents, such as `7.5`), and exports from older versions still import unless an amount is above $999,999.99.

### Known limits
- Update the backend first and do not edit benefit amounts until both halves run 1.5.0.0. A new frontend talking to an old backend saves amounts 100 times too large, and the upgrade then multiplies them again. The README's update steps say how.
- Reload any open tabs after the upgrade. A tab still running the old page sends whole dollars, which the new backend saves as cents.
- An import file that you edited by hand with more than two decimal places is rounded to the nearest cent.
- Exports that contain cents cannot be imported into older versions of the app.

## [1.4.0.0] - 2026-12-02

### Added
- A setting that locks the setup wizard (`SETUP_TOKEN`). When it is set, the wizard asks for the value, and nobody who does not know it can configure a new instance before you do.
- Docker Compose and the cloud VM stack pass `SETUP_TOKEN` to the backend, and both deploy guides in the README now set it before the first visit.

## [1.3.0.0] - 2026-11-16

### Added
- Run an instance for a few invited people with no server to look after. The frontend and the backend both run on Vercel and the data lives in a hosted Postgres database. The README section "Deploy for friends and family" has the steps.
- Invite list. With registration turned off, the admin panel keeps a list of email addresses, and only those accounts can join by signing in with their provider.
- A setting that reserves the first account, the admin, for one email address (`OWNER_EMAIL`), so nobody else can claim a new instance by signing in first.
- A setting that turns card details off (`CARD_VAULT_ENABLED=false`). No card numbers are stored and the Card details pages and links disappear.
- The backend can refuse every request that did not come through your own frontend without a reverse proxy in front of it (`PROXY_SECRET`), and can take its encryption key from the environment (`ENCRYPTION_KEY`).
- The backend test suite now also runs against a real Postgres database on every pull request.

### Changed
- The database can be Postgres as well as SQLite. Docker installs keep using SQLite and need no change.

### Known limits
- The admin panel's Backup button works on SQLite only. On Postgres, use the database provider's backups.
- This setup has not been tried on a live Vercel deploy yet. The steps come from Vercel's documentation and a local Postgres. Rate limits there may count every visitor as one address.
- A card name, image or template id longer than 200 characters is refused with a server error on Postgres, where SQLite stored it.
- `OWNER_EMAIL` takes effect after the setup wizard is finished. Until then, whoever opens a new instance first can configure it.

## [1.2.0.0] - 2026-11-16

### Added
- Open the app from a phone anywhere. There is now a documented way to run the frontend on Vercel and the backend on a small cloud VM, with the database and keys staying on the VM's disk. The README has the steps for the first deploy, updates, and restoring a backup.
- The backend in that setup answers only requests that come through your own frontend. Anyone who finds its address directly gets a 404.
- An automatic check on every pull request that starts the VM setup and confirms the backend refuses requests without the shared secret.

### Changed
- On Vercel, the build label shows the deployed commit.
- Pages no longer request a missing `/__env.js` file when the app runs outside Docker.

### Known limits
- How Vercel passes the visitor's address to the backend is taken from Vercel's documentation and has not been measured on a live deploy. The per-account login limit does not depend on it.

## [1.1.0.0] - 2026-11-16

### Added
- Bank accounts page: track each account's bank, type, monthly fee and how to waive it, per household member.
- Opening bonus tracking: amount, requirement, deadline countdown (red inside 14 days), earned or missed result, and a safe-to-close date.
- Earned and pending bonus totals that follow the profile filter.
- Frontend tests (vitest), run in CI.

### Changed
- Deleting a profile now also deletes its bank accounts, and the confirmation says so.

### Known limits
- The per-profile JSON export does not include bank accounts. Use the database backup.

## [1.0.0.0] - 2026-11-16

Baseline for this fork: the upstream plan.cards tracker as of its October 2026
card catalog refresh. Versioning starts here; upstream itself is unversioned.
