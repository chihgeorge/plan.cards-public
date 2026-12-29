# Changelog

All notable changes to this fork are recorded here. Versions use four parts,
`MAJOR.MINOR.PATCH.MICRO`, read from the `VERSION` file at the repository root.
Each pull request adds a `changelog.d/` fragment instead of editing this file;
just before the merge, `/gstack-ship` restamps the branch, folding the fragments
into a new section and bumping the version (`changelog.d/README.md`).

## [1.24.1.0] - 2026-12-29

### Fixed
- The hosted backend on Vercel starts faster and uses less CPU. Its bundle was over the Python builder's 225 MiB limit, so every cold start reinstalled 56 packages before it could answer. The Vercel build now recompresses the card images losslessly and drops byte-identical duplicates (served from the copy it keeps), and Uvicorn's optional speedups moved to `backend/requirements-server.txt` (Docker and local dev only). The bundle went from 251.93 MiB to under the limit; card images look the same.
- `GET /api/mcp` now answers 405 at once. The connector server never sends messages on its own, so the event stream a GET opened sat idle until the 5-minute platform timeout, and each reconnect could start a new instance.

## [1.24.0.0] - 2026-12-15

### Added
- Connect claude.ai to plan.cards without a token: add a custom connector with the connector URL, sign in to plan.cards on the page Claude opens, choose whether it may also record credit usage, and allow it. The connection shows under Connected apps and can be revoked there. Clients that can send a header keep using personal tokens. If the backend is reached at a different address from the site, set `PUBLIC_URL` to the site's address.

## [1.23.0.0] - 2026-12-15

### Added
- Tell Claude what you used: the Claude connector has a second tool, `record_credit_usage`, that adds an amount to a credit's current period (a negative amount corrects an entry). Create the personal token with **Also let it record credit usage you report** ticked to allow it.
- Connected apps lists the last week's writes under each token.

### Changed
- A bank-sync statement credit and a usage entry landing at the same moment both count; before, one could overwrite the other.

### For contributors
- New table `mcp_audit_log` (migration `a7d3e9c1f584`): one row per write call, refused ones included; the daily cap of 20 calls per token counts them.

## [1.22.1.0] - 2026-12-15

### Changed
- TODOS drops "Credits that arrive by themselves count as used", shipped in 1.22.0.0.

## [1.22.0.0] - 2026-12-14

### Changed
- Uber Cash, Bilt Cash, DoorDash and Lyft credits now count as used as soon as each period starts, because the issuer deposits them into your account by itself. They no longer show in the "reset on Dec 31" list, in credit reminders or as unused.

## [1.21.0.0] - 2026-12-14

### Added
- Bank sync: **Find new cards** on a connected bank reopens Plaid's account picker, so a card opened after you connected the bank can be shared and linked without disconnecting. Before, a new card never showed up under Link accounts.

## [1.20.0.0] - 2026-12-14

### Added
- Claude connector, read-only: with `MCP_ENABLED=true` (and any auth mode but open), the backend serves an MCP server at `/api/mcp` with one tool, `list_unused_credits`, which lists the credits with money left this period, soonest reset first, and flags credits on bank-synced cards. Claude signs in with a personal token you create under Connected apps in the account menu; it lasts 90 days, only its hash is stored, and changing your password, an auth mode change or deactivating the user stops it.

### Changed
- Backend dependencies: pydantic 2.14.4 and the official MCP Python SDK (`mcp` 2.3.0).

## [1.19.4.0] - 2026-12-14

### Changed
- TODOS lists three workflow follow-ups: pin the Python version, a live production check, and branch cleanup.

## [1.19.3.0] - 2026-12-14

### Changed
- The README clone command points at the public repository, `chihgeorge/plan.cards-public`.
- A CI comment no longer calls the repository private.

## [1.19.2.0] - 2026-12-12

### Changed
- CI uses fewer Actions minutes: a new push to a pull request cancels its run still in progress, and a pull request runs only the backend, frontend and deploy jobs its changed files need. A push to main and a run by hand still test everything.

## [1.19.1.0] - 2026-12-12

### Added

- An Atmos Ascent card now gets its $99 companion fare as a certificate once its $6,000 yearly spend is met. The fare has no published value, so it counts toward the earn-back only after you enter a price.

## [1.19.0.0] - 2026-12-12

### Added

- The earn-back section says when the annual fee has not posted yet and the card's fee is used in its place, so an expected fee no longer looks like a charged one.

## [1.18.0.0] - 2026-12-12

### Added
- The annual-fee earn-back section now lists free nights and companion certificates that expired without being used, so a lost award stays visible instead of disappearing.

## [1.17.1.0] - 2026-12-11

### Changed

- A new Chase World of Hyatt or Ritz-Carlton anniversary free night is now dated eight weeks after the annual fee, when Chase usually posts it, so its expiry date and the expiry alert line up with the real certificate. It counts once that date arrives. A free night already on a card keeps its dates unless a posted fee moves its fee year.
- On a card judged per calendar year, an anniversary free night now counts in its anniversary's year, alongside that year's fee, even when it is issued in January.

## [1.17.0.0] - 2026-12-10

### Added
- Upcoming Alerts now lists a free night or companion certificate that expires within 30 days and has not been used yet.

## [1.16.3.0] - 2026-12-10

### Fixed
- A card whose issuer bills the annual fee on a date far from its opening anniversary is no longer charged a second, phantom fee in the same year. The next fee is now a year after the last one posted.
- A free night or companion certificate counts toward the earn-back as soon as it is issued, at its published value. It stops counting if it expires unused. Before, it counted only once you marked it used.
- A free night an older version filed under that phantom anniversary moves to the nearest fee you actually paid, so one fee year no longer counts two free nights for one fee.

## [1.16.2.0] - 2026-12-10

### Fixed
- A card whose credits all reset on the calendar now judges its annual-fee earn-back per calendar year (the fee charged that year against what it returned that year), so a January–December credit no longer counts toward two fee years. Cards with any cardiversary credit, or no credits, keep fee years.

## [1.16.1.0] - 2026-12-09

### Fixed
- Annual-fee earn-back counts every credit period that overlaps the fee year. It used to count only periods that started inside it, so a card whose fee posted in April or November left out that calendar year's annual, semi-annual and quarterly credits. A period that straddles the fee date counts in both fee years.

## [1.16.0.0] - 2026-12-09

### Added
- Credits: each unused credit shows the last day to charge it ("Charge by"), 4 days before its period ends, because a charge has to post inside the period to count. `safe_by_date` on benefits in the API.
- Upcoming Alerts lists unused credits whose period ends within 10 days, with the amount left and the charge-by date. Dismissing one hides it for that period.

## [1.15.2.0] - 2026-12-09

### Fixed
- Annual fee earn-back: after a product change that restarts the fee anniversary, the fee year now runs from the change date instead of the original open date.

## [1.15.1.0] - 2026-12-09

### Changed
- CLAUDE.md skill routing sends ship, deploy and PR requests to `/gstack-ship`, the name gstack uses since 1.106; `/ship` now starts the Claude Code built-in.

## [1.15.0.0] - 2026-12-09

### Added
- Annual fee earn-back: each card with a fee shows whether its current fee year (fee posting to the next fee) has earned the fee back, counting statement credits, free-night certificates and companion awards you have used, anniversary points and, in the first fee year only, the signup bonus. Credits are exact; certificates count at the lowest published value or the cash price you enter; points show as a low–high range from `card_templates/_programs.yaml`, and the verdict uses the low end. Lounges, insurance and points earned on spend are not counted.
- Certificates (`card_certificates`, migration `b9d4f2e6a1c3`): anniversary awards and spend-threshold awards are created from the card template, each with its own issue and expiry date. API: `GET/POST /api/cards/{id}/certificates`, `PUT/DELETE /api/cards/{id}/certificates/{cert_id}`, `GET /api/cards/{id}/value?back=N`, `GET /api/value`. Certificates are in the per-profile JSON export and import.
- Card templates: `program:` on a card, `anniversary_awards:` and spend-threshold `awards:`, filled in for World of Hyatt, Ritz-Carlton, Hilton Aspire, Atmos Summit and Venture X. The Atmos Summit 100K companion value is derived, not published.
- Dashboard: a "Cards earning back their fee" tile with the list of cards and their verdicts.

## [1.14.1.0] - 2026-12-09

### Fixed
- When the bank takes back a statement credit after its period has reset, the credit now comes out of that earlier period's usage too, so "Credits Used" and "Net vs fees" no longer count it.

## [1.14.0.0] - 2026-12-09

### Added
- The profile JSON export now includes how much of each credit you used in earlier periods, so "Credits Used this year" survives a re-import or a move to another instance.

## [1.13.2.0] - 2026-12-09

### Fixed
- If a card page stays open past the day a credit resets, saving its "used" amount now says the credit started a new period instead of writing that amount into the new period.
- A retired credit's history shows the period its last amount belongs to, not today's, and no longer takes rows for periods after it was retired.
- A retired credit that had never recorded a period now counts its saved amount toward this year's total, and a retired monthly credit on a card opened at the end of a month shows the right end date after a short month.
- The dashboard's credits list no longer carries every credit's full usage history; the card page still shows it.

## [1.13.1.0] - 2026-12-09

### Changed
- The Credits widget on the dashboard hides credits that were already used up when the page loaded. A "Show used (n)" button at the end of the credits list brings them back. In each section (monthly, quarterly and so on) they are listed after the credits that still have money left. Spend thresholds are not affected.
- A credit you use up while the page is open stays where it is, and is hidden the next time the page loads.
- When a used credit is hidden, its revealed card details close with it.

## [1.13.0.0] - 2026-12-09

### Added
- The card page now shows, for each credit, how much you used this year. Open it to see every period's amount, correct any of them (including lowering the current period, so a mistaken "fully used" can be undone), or record an earlier period.
- The Benefits & Credits section shows the card's credits used this year next to its annual fee.
- The benefits API returns each benefit's ended periods as `usage_history`.
- Credits you have fully used this period now sit at the bottom of the card's Benefits & Credits list, so the ones still open come first.

## [1.12.1.0] - 2026-12-08

### Changed
- Versioning moved to changelog fragments. A pull request no longer edits `VERSION` or the CHANGELOG sections by hand; it adds a `changelog.d/<branch-slug>.md` file, with a `bump:` line only when the change raises more than PATCH (minor or major). Just before the merge, `/gstack-ship` restamps the branch. It folds the fragments into one CHANGELOG section and raises the version, and CI checks that stamp commit. Parallel pull requests no longer collide on `VERSION` and the top of the CHANGELOG.
- CI has a new `changelog` job that checks each pull request's fragment, or its stamp.

## [1.12.0.0] - 2026-12-08

### Added
- See how much credit you used this year. The Portfolio Overview on the dashboard has a "2026 Credits Used" tile that adds up every credit used this calendar year, on open and closed cards. Under it, "Net vs fees" subtracts this year's estimated annual fees. Spend-toward-a-reward items are left out.
- Usage from a credit's earlier periods is now kept when the period resets, so a monthly credit used in March still counts in December.
- Fill in earlier periods by hand through the API (`PUT /api/cards/{card_id}/benefits/{benefit_id}/history`), for the months before this version kept history.

### Known limits
- A credit period counts toward the year it starts in. A cardiversary credit whose year began last year counts there, even for usage recorded this year.
- The per-profile JSON export does not include earlier periods. The full database backup does.
- History starts with this version. The tile shows only the current period until earlier periods are filled in.

## [1.11.0.0] - 2026-12-07

### Added
- From November 1, the Credits widget on the dashboard shows a banner listing every credit you haven't used up that resets on Dec 31. Credits are grouped by monthly, quarterly, half-year and annual, with the total left and how many days remain. Click a credit to open its card.

### Changed
- While a bank connection is still loading its history, each daily sync writes one log line with the status Plaid reports. If the open date estimate fails, that is logged too. This helps find why a connection stays in history mode, where credits wait in the review list and are not applied on their own.

### Known limits
- The banner counts only what is recorded in the app. Credits the bank sync can't see, such as Uber Cash, must be marked as used by hand, or they show as unused.

## [1.10.0.1] - 2026-12-07

### Changed
- TODOS.md lists nine feature ideas from a review of another credit card perks project, starting with a year-end banner for credits that expire on Dec 31 and expiring credits in the alerts list. Nothing in the app changes.

## [1.10.0.0] - 2026-12-04

### Added
- Use plan.cards in Traditional Chinese. A language button (繁體中文 / English) sits in the top bar, in the mobile menu and on the sign-in page. Your choice is saved in this browser and applies to every page, dialog, message and toast.
- Dates follow the chosen language, for example "2025年1月5日" in Chinese and "Jan 5, 2025" in English.

### Known limits
- Card names, benefit names, issuer names and messages from the server stay in English.
- If you saved Chinese, a page shows English for a moment while it loads.
- The "Next fee" countdown on a card's page and an error message already on screen keep the old language after you switch, until the page changes. The tooltip date on the "Next fee" tile is always English.

## [1.9.0.0] - 2026-12-04

### Added
- Fix a card that was saved as the wrong card. The card's page has a "Wrong card?" button that opens a searchable list of card templates. Picking one changes the card's name, annual fee and credits to the new card's, without adding a product change to its history. Fees the bank already posted are kept, and approximate fee dates are rebuilt from the open date. Credit you already used, and your bank sync credit rules, move to the same credit on the new card when it has one.

### Changed
- Card search finds cards from partial words, abbreviations and small typos. "sapp pref" finds Chase Sapphire Preferred, and "American Express" finds Amex cards. This works in the bank import dialog and in the new "Wrong card?" list.
- When you import from a bank, the suggested card no longer needs the bank's account name to match a template word for word. When two cards are about equally likely, no card is suggested and you pick one.

### Known limits
- "Wrong card?" is not offered for a card that has a product change in its history. Delete the card and add it again instead.
- Changing the card replaces a nickname you gave it, and its personal or business setting, with the new template's.

## [1.8.0.0] - 2026-12-04

### Added
- Pick the right card when you import from a bank. Each account in the import dialog now has a search box and a list of every card template, so a wrong suggestion can be changed before saving.
- You can leave a card's open date blank when you import it. The daily sync fills it in from the card's oldest transaction once the bank has sent its full history, usually by the next day. The card shows "(estimated)" next to the date. An estimated date counts toward Chase 5/24, but no annual fee events are built from it until you save the card's edit form, which confirms the date.

### Changed
- New bank connections ask Plaid for 24 months of transactions instead of 90 days, so older cards can get an estimate.
- While a new connection is still loading its history, credits older than 90 days are ignored, and newer ones go to the review list as before.

### Known limits
- Bank connections made before this version still have 90 days of history and still need the open date typed in. To get 24 months, disconnect the bank and connect it again (a new Plaid connection). Some banks, Capital One for one, share only 90 days whatever is asked.
- No estimate is made for a card whose first transaction is near the start of the shared history, or for the card that holds the bank's oldest transaction. That includes every bank with one card and no other account. Type those dates in.
- A card that sat unused for a long time gets a recent estimate, and that date counts toward 5/24 until you correct it.
- A card imported while the daily sync is finishing a bank's history can miss its estimate. Type the date in.
- Saving the edit form for any reason confirms the estimated date. The "(estimated)" mark is not kept in the JSON export.

## [1.7.0.0] - 2026-12-03

### Added
- Bank sync now fills in annual fees and statement credits on its own. Once a day the server reads new transactions on linked cards. A posted annual fee replaces the estimated fee event and sets the next fee date. A statement credit adds to the matching benefit's usage for the current period.
- A **Banks** tab in the admin panel. Connect a bank through Plaid, choose which card each account is, reconnect a bank that asks you to sign in again, or disconnect it.
- **Review bank credits** on the summary page. A credit the sync can't match waits here. Assign it to a benefit once and later credits with the same statement name apply on their own, or dismiss it.
- The daily sync runs from Vercel Cron on a hosted backend (set `CRON_SECRET`) or from a host crontab with Docker (`python -m app.services.plaid_sync`). The README's "Bank sync" section has both.

### Changed
- Only statement lines that say "credit" are applied without asking. A plain merchant refund always goes to the review list.
- The first sync after connecting a bank reads 90 days of history and sends every credit in it to the review list, so credits you already counted by hand are not counted twice.
- If the bank removes or corrects a transaction, the sync undoes what it applied. A benefit period that already reset is left alone.
- Disconnecting a bank or deleting its profile now removes the connection at Plaid, so it stops counting toward your Plaid bill. Two connection attempts for the same bank at once now get a clear error instead of a server error.

### Known limits
- An "annual fee" charge whose amount doesn't match the card's fee is skipped, so a fee increase the card doesn't know about is not recorded.
- Transactions on a connected bank account that isn't linked to a card yet are skipped, and they are not read again when you link that account later.
- If you assign a statement name to one benefit and later to another, the first choice keeps applying to future credits.
- With Plaid keys removed from the server, a profile that still has a bank connection can't be deleted until the keys are back.

## [1.6.0.0] - 2026-12-03

### Added
- The backend can connect a bank through Plaid and turn its credit card accounts into cards. An admin connects a bank for one of their profiles. The server then lists that bank's credit cards and suggests either a matching card you already have (same last digits) or a card template. Each account can be created as a new card or linked to an existing one. There is no page for this in the app yet; it is the groundwork for automatic bank sync.
- Bank sync is off unless the server has Plaid keys (`PLAID_CLIENT_ID`, `PLAID_SECRET`, `PLAID_ENV`). It is always off in open mode, and only admins can use it. `GET /api/auth/mode` reports whether it is on.
- The bank's access token is stored encrypted with the server's encryption key and is never sent back in any response or included in the JSON export.
- A card imported from a business card template is saved as a business card, so it does not count toward Chase 5/24.

### Changed
- Deleting a card also removes its bank link, so that bank account can be imported again. Restoring the card does not bring the link back.

### Known limits
- Do not turn on production Plaid keys yet. Disconnecting a bank, deleting a profile or user, and some failed connection attempts do not tell Plaid to remove the connection, and Plaid keeps billing for it. Two connection attempts for the same bank at the same moment can also end in a server error.
- No transactions are pulled yet, so annual fees and credits are not filled in from the bank.
- Connecting has only been tested against a simulated Plaid, not Plaid's sandbox.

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
