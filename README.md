# plan.cards

Self-hosted credit card lifecycle tracker. Keep tabs on every card you open, close, or product-change — plus benefits, annual fees, and issuer rules like Chase 5/24.

## Deploy

```bash
git clone https://github.com/chihgeorge/plan.cards-public.git
cd plan.cards-public
docker compose up -d
```

Open **http://localhost:3000** (or your server's IP/hostname) and follow the setup wizard. Only port 3000 is published — the frontend proxies API requests to the backend over the internal Docker network, and the backend is never reachable from outside.

Set `HOST_PORT` to publish on a different port:

```bash
HOST_PORT=8080 docker compose up -d
```

### Behind a reverse proxy (Coolify, Caddy, nginx, Traefik)

`docker-compose.yaml` deliberately declares no host ports; the published port lives in `docker-compose.override.yml`, which a bare `docker compose up -d` merges in automatically. Platform deployments pass an explicit compose file, which suppresses that merge:

```bash
docker compose -f docker-compose.yaml up -d
```

Both containers then stay on the internal network with nothing bound to the host, and your proxy routes to the `frontend` service on port 3000. This is the right shape for Coolify — a fixed published port collides when several apps share a host.

> **Note for Coolify:** point the app at `docker-compose.yaml`. Coolify deploys with an explicit `-f`, so `docker-compose.override.yml` is ignored and no host port is bound.

## Deploy to the cloud (Vercel + a free VM)

For opening the app from a phone anywhere. The frontend runs on Vercel; the backend, the SQLite database and the keys stay on one small VM with a persistent disk. Cost: $0 on Vercel Hobby plus a Google Cloud `e2-micro` in the Always Free tier (check the current free-tier terms and set a budget alert, step 1).

```
phone ──HTTPS──▶ Vercel (Next.js) ──HTTPS + secret header──▶ Caddy ──▶ backend ──▶ /data (SQLite, keys)
```

How it is protected:

- The app's own login. Choose **multi-user** in the setup wizard; login rate limiting stays on.
- HTTPS on both hops. Caddy gets the backend's certificate automatically.
- The backend answers only requests that carry a shared secret, which the Vercel frontend adds (`frontend/src/middleware.ts`, checked in `deploy/Caddyfile`). Anyone who finds the backend's address directly gets a 404.
- The backend port is never published. The VM serves only ports 80 and 443 (plus Google Cloud's key-only SSH).

### First deploy

You need a DNS name for the backend, for example `api.example.com` on a domain you own, or a free [DuckDNS](https://www.duckdns.org) name.

1. **Google Cloud**: create a project, then **Billing → Budgets & alerts** and add a $1 budget with email alerts.
2. **Create the VM**: Compute Engine → Create instance. Machine type `e2-micro`, region `us-west1`, `us-central1` or `us-east1` (the only free ones), boot disk Debian 12, 30 GB *standard* persistent disk, tick **Allow HTTP traffic** and **Allow HTTPS traffic**.
3. **DNS**: point your backend name at the VM's external IP (an `A` record, or the DuckDNS form).
4. **Install Docker** (SSH button in the console):
   ```bash
   curl -fsSL https://get.docker.com | sudo sh
   sudo apt-get install -y git unattended-upgrades
   ```
5. **Get the code.** For a private repository, make a read-only deploy key: run `ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519 && cat ~/.ssh/id_ed25519.pub`, add the printed key under the repository's **Settings → Deploy keys**, then:
   ```bash
   git clone git@github.com:<owner>/plan.cards.git && cd plan.cards/deploy
   ```
6. **Configure and start** (replace the domain):
   ```bash
   printf 'API_DOMAIN=api.example.com\nPROXY_SECRET=%s\nSETUP_TOKEN=%s\n' "$(openssl rand -hex 32)" "$(openssl rand -hex 16)" > .env
   chmod 600 .env
   sudo docker compose up -d --build
   cat .env
   ```
   Keep the `PROXY_SECRET` value for step 8 and `SETUP_TOKEN` for step 9. The first build takes a few minutes on an `e2-micro`.
7. **Check it.** The first command must print `404`, the second `{"status":"ok"}`:
   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' https://api.example.com/api/health
   curl -s -H "X-Proxy-Secret: $(grep PROXY_SECRET .env | cut -d= -f2)" https://api.example.com/api/health
   ```
8. **Vercel**: import the repository as a new project. Set **Root Directory** to `frontend`, and add two environment variables: `BACKEND_URL` = `https://api.example.com` (it must start with `https://`) and `BACKEND_PROXY_SECRET` = the `PROXY_SECRET` value. Tick **Production** only for both (untick Preview and Development), so preview builds of other branches cannot reach your data. Deploy.
9. **Run the setup wizard.** Open the Vercel URL, choose **multi-user** and enter `SETUP_TOKEN`. Without it, whoever opens the URL first becomes the admin. Then open the admin panel, turn **User Registration** off (it is on by default, and anyone who finds the URL could sign up), and create the second account with **Add User**.
10. **Save the keys.** Database backups do not contain them, and without `.encryption_key` a restored database cannot decrypt card details. Store both lines in a password manager:
    ```bash
    sudo docker compose exec backend sh -c 'cat /data/.encryption_key; echo; cat /data/.secret_key'
    ```

### Update

Vercel redeploys the frontend on every push to `main`. For the backend, on the VM:

```bash
cd plan.cards/deploy && git pull && sudo docker compose up -d --build
```

Database migrations run on start. Download a backup first (see below).

The frontend and the backend must run the same release. Vercel redeploys the frontend as soon as you push, so update the backend right away, and do not edit benefit amounts until it is done. In v1.5.0.0, a new frontend talking to an old backend saves amounts 100 times too large, and the upgrade multiplies them again.

### Restore a backup on the VM

Upload the backup file to the VM (the SSH window has an upload button; it lands in your home folder), then:

```bash
cd plan.cards/deploy
sudo docker compose stop backend
sudo docker run --rm -v plan-cards_db-data:/data -v "$HOME":/restore alpine sh -c \
  'rm -f /data/cards.db-wal /data/cards.db-shm && cp /restore/plan-cards-YYYYMMDD-HHMMSS.db /data/cards.db && chown 1001:1001 /data/cards.db'
sudo docker compose start backend
```

On a **new** VM, do steps 1 to 7 of the first deploy before the restore above (the first start creates the data volume with the right owner). Also put the saved keys back before starting the backend again, or card details and OAuth secrets stay unreadable:

```bash
sudo docker run --rm -i -v plan-cards_db-data:/data alpine sh -c \
  'cat > /data/.encryption_key && chmod 600 /data/.encryption_key && chown 1001:1001 /data/.encryption_key'
```

Paste the key, press Enter, then Ctrl-D. Repeat with `.secret_key`, or skip it and everyone logs in again.

## Deploy for friends and family (Vercel + hosted Postgres)

For an instance a few invited people share, with no machine to look after. Both the frontend and the backend run on Vercel; the data lives in a hosted Postgres database such as [Neon](https://neon.tech). People sign in with Google, only the emails you invite can join, and nobody's card numbers are stored. Cost: $0 on the free plans of both at the time of writing (check their current terms).

```
phone ──HTTPS──▶ Vercel (Next.js) ──HTTPS + secret header──▶ Vercel (FastAPI) ──▶ hosted Postgres
```

Know the trade-offs before you invite anyone:

- You can read everything your guests enter. Say so when you invite them.
- The first request after a quiet period takes a few seconds while the function and the database wake up.
- The admin panel's **Backup** button is SQLite-only. Use your database provider's backups.
- Login rate limits are counted per running function, so they are looser than on a single server.
- The spare card images named `forum_img_*` are left out of the backend function to stay under Vercel's 225 MB function limit, so they are not offered as alternate card art.

### First deploy

1. **Database**: create a Postgres database and copy its connection string (on Neon, the *pooled* one). It starts with `postgresql://`.
2. **Make four secrets** on your own computer and keep them in a password manager:
   ```bash
   openssl rand -base64 32                                  # SECRET_KEY
   python3 -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"   # ENCRYPTION_KEY
   openssl rand -hex 32                                     # PROXY_SECRET
   openssl rand -hex 16                                     # SETUP_TOKEN
   ```
   Losing `ENCRYPTION_KEY` makes the stored Google client secret unreadable; you would have to enter it again.
3. **Backend on Vercel**: import the repository as a new project with **Root Directory** `backend`. Leave "Include files outside the root directory" on (the build copies `card_templates/` in). Add these environment variables for **Production** only, then deploy:

   | Name | Value |
   |---|---|
   | `DATABASE_URL` | the connection string from step 1 |
   | `SECRET_KEY` | from step 2 |
   | `ENCRYPTION_KEY` | from step 2 |
   | `PROXY_SECRET` | from step 2 |
   | `CARD_TEMPLATES_DIR` | `card_templates` |
   | `CARD_VAULT_ENABLED` | `false` |
   | `OWNER_EMAIL` | your own Google address; in **Multi-User with OAuth** mode the first account, the admin, must sign in with this Google-verified email |
   | `SETUP_TOKEN` | from step 2; the setup wizard asks for it, so nobody else can configure the new instance |
   | `TEMPLATE_RELOAD_INTERVAL` | `0` |

4. **Check it.** With the backend's Vercel address, the first command must print `404`, the second `{"status":"ok"}`:
   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' https://<backend>.vercel.app/api/health
   curl -s -H "X-Proxy-Secret: <PROXY_SECRET>" https://<backend>.vercel.app/api/health
   ```
5. **Frontend on Vercel**: import the repository again as a second project with **Root Directory** `frontend`. Add `BACKEND_URL` = the backend address from step 4 and `BACKEND_PROXY_SECRET` = `PROXY_SECRET`, both for **Production** only. Deploy.
6. **Google sign-in**: in the [Google Cloud console](https://console.cloud.google.com/apis/credentials) create an OAuth client of type *Web application* with the redirect URI `https://<frontend>.vercel.app/auth/callback?provider=google`. Keep the client ID and secret for the next step.
7. **Run the setup wizard.** Open the frontend address, choose **Multi-User with OAuth**, enter `SETUP_TOKEN`, pick Google and enter the client ID and secret (the wizard shows the same redirect URI). Without `SETUP_TOKEN`, whoever opens the address first can configure the instance. Then sign in with Google yourself: the first account is the admin. `OWNER_EMAIL` reserves that account for you, only in **Multi-User with OAuth** mode; the other modes ignore it. It needs a provider that returns a verified email, which Google does. If the value is mistyped, every first sign-in is refused with "Registration is disabled" until you correct the variable.
8. **Close the door.** In the admin panel turn **User Registration** off, then list your guests under **Invited emails**, one address per line. Only those Google accounts can join.

Vercel redeploys both projects on every push to `main`. A new database gets its tables on the first start; later schema changes are applied on start too.

The two projects deploy separately and either can finish first. After a release whose CHANGELOG says so (v1.5.0.0 does), wait until both deployments are done before anyone edits benefit amounts, and reload open tabs.

## Backup

**Admin → Settings → Backup → Download backup.** This produces a complete, consistent snapshot of the database — every profile, plus users, auth mode, and OAuth configuration. It is safe to run while the app is in use.

To restore:

```bash
docker compose stop
docker run --rm -v plan-cards_db-data:/data -v "$PWD":/restore alpine \
  cp /restore/plan-cards-YYYYMMDD-HHMMSS.db /data/cards.db
docker compose start
```

> **Don't copy `cards.db` by hand while the stack is running.** The database uses WAL mode, so recent commits live in `cards.db-wal` until a checkpoint — `docker cp` of `cards.db` alone silently produces a backup that is missing your latest changes, and it looks fine until you restore it. Use the download button, or stop the stack first and copy `cards.db`, `cards.db-wal` and `cards.db-shm` together.

Note that `docker compose down -v` destroys the volume, which includes the database, the signing key, and the OAuth encryption key.

The JSON import/export in the profile menu is a separate, portable per-profile format — useful for moving cards between profiles or instances, but it is not a full backup. It covers cards only, including credit usage from earlier periods: bank accounts are not in the JSON export, so use the database backup for those.

## Bank sync (optional)

An admin can connect a bank through [Plaid](https://plaid.com) and link its credit card accounts to cards. Once a day the server reads new transactions on linked cards: a posted annual fee replaces the estimated fee event and sets the next fee date, and statement credits fill in benefit usage. A credit it can't match goes to **Review bank credits** on the summary page; assigning it once teaches the sync that statement name. Only lines that say "credit" are applied on their own, so a plain merchant refund always comes to the review list. A new bank connection asks Plaid for 24 months of history (connections made before v1.8.0.0 have 90 days). Until the bank has sent all of it, every credit from the last 90 days goes to the review list, because you may already have counted them by hand, and older credits are ignored. Card payments are ignored.

1. Get keys at [dashboard.plaid.com](https://dashboard.plaid.com) and set `PLAID_CLIENT_ID`, `PLAID_SECRET` and `PLAID_ENV` (`sandbox` to try it, `production` for real banks) on the backend. Bank sync stays off in open auth mode.
2. Run the daily sync:
   - **Docker:** add a host crontab line, for example `0 11 * * * cd /path/to/plan.cards && docker compose exec -T backend python -m app.services.plaid_sync`. On the cloud VM, run it from `plan.cards/deploy` with `sudo docker compose`, and put the Plaid keys in `deploy/.env`.
   - **Vercel backend:** set `CRON_SECRET` (`openssl rand -hex 32`) on the backend project. `backend/vercel.json` already schedules the call.
3. Open **Admin → Banks → Connect a bank**, then choose for each account which card it is. A new card's open date can be left blank: the daily sync estimates it from the card's oldest transaction once the bank has sent its full history, and the card shows it as "(estimated)" until you save the card's edit form. Connections made before v1.8.0.0 still need the date typed in.

Disconnecting a bank, or deleting the profile it belongs to, also removes the connection at Plaid, so it stops counting toward your Plaid bill. Connecting the same bank again later starts a fresh history. (When a bank only asks you to sign in again, use **Reconnect**, which keeps the history.) A card opened after you connected a bank is not shared with Plaid yet: use **Find new cards** on that bank to pick it, then link it like the others. The bank's access token is stored encrypted with the server's encryption key: a backup restored without `/data/.encryption_key` (or `ENCRYPTION_KEY`) has to reconnect every bank.

## Connect Claude (optional)

Claude can read your statement credits through a connector: ask it "which credits haven't I used yet?" and it lists each credit with money left this period, soonest reset first. With a token that may record usage, you can also tell it "I used $15 of Uber Cash" and it adds that to the credit's current period.

1. Set `MCP_ENABLED=true` on the backend. The connector stays off in open auth mode.
2. Open the account menu and copy the connector URL under **Connected apps** (your site's address followed by `/api/mcp`).
3. Add it to Claude:
   - **claude.ai** (and the Claude apps): add a custom connector with that URL and nothing else. Claude opens a plan.cards page where you sign in, choose whether it may also record credit usage, and allow it. It stays connected until you revoke it under **Connected apps**; changing your password or the auth mode also ends it.
   - **Clients that can send a header** (Claude Code, for example): create a personal token under **Connected apps** and send it as a bearer token in the `Authorization` header. Tick **Also let it record credit usage you report** if it may record usage. The token is shown once; it works for 90 days and can be revoked there at any time. Changing your password or the auth mode also ends every token made before it.

   Sign-in works through the site's own address. If the backend is reached at a different address from the one in the browser, set `PUBLIC_URL` on the backend to the browser's address (for example `https://cards.example.com`).

What Claude sees: today's date and, for each unused credit, the card's name and issuer, the profile's name, the benefit's name and how often it resets, the amount, amount used and left, the period dates and days until reset, whether the card is bank-synced, and the app's internal ids for the benefit, card and profile. Your questions and those answers go to Anthropic under the terms of your Claude account. Card numbers, card notes, card details from the vault and bank data are never sent.

What Claude can change: only the amount used in a credit's current period, one credit per call. The total must stay between $0 and the credit's amount, and each connection may make at most 20 such calls a day (refused ones count). Every call is logged, and the last week's writes are listed under the connection in **Connected apps**; a wrong entry is undone with a negative amount or on the card page. If the card is bank-synced, Claude is told that the bank may add the same credit again when it posts.

## Features

- **Card lifecycle tracking** — open dates, close dates, product changes, annual fee dates
- **5/24 counter** — per-profile tracking with projected drop-off dates
- **Benefits & credits tracking** — statement credits, spend thresholds, and usage per reset period. The card page shows each credit's use this year, and you can correct any period's amount or record an earlier one. From November 1 the dashboard's Credits widget lists the unused credits that reset on Dec 31, and the Portfolio Overview totals the credits used this calendar year against the year's estimated annual fees
- **Annual-fee earn-back** — each card with a fee shows whether its current fee year has earned the fee back from used credits, certificates, anniversary points and the first year's signup bonus, and the Portfolio Overview counts the cards that have. A card whose credits all reset on the calendar is judged per calendar year instead, so a January–December credit counts once. A certificate from that year that expired without being used stays listed as expired unused, without counting toward the fee. The dashboard's Upcoming Alerts lists an unused free night or companion certificate in the 30 days before it expires
- **Multiple profiles** — track cards for household members separately
- **Bank sync (optional)** — annual fees and statement credits from your bank through Plaid
- **Claude connector (optional)** — ask Claude which credits you haven't used yet, and tell it what you used, through a connector signed in with a personal token
- **Bank accounts & opening bonuses** — per-profile accounts with bonus requirement, deadline countdown, and safe-to-close date
- **Three views** — list, calendar, and timeline
- **Product change history** — full chain of product changes with event tracking
- **Import / export** — back up and restore your data as JSON
- **Flexible auth** — open access, single password, multi-user, or OAuth (Google, GitHub, etc.)
- **English or Traditional Chinese (繁體中文)** — a language button in the top bar, the mobile menu and the sign-in page; the choice is saved in the browser. Card, benefit and issuer names and server messages stay in English
- **446 community card templates** — pre-built YAML templates across 37 issuer directories

## Card Templates

Templates live in `card_templates/<issuer>/<card_name>/` as YAML files with optional card images. They ship with the app — when you add a card, pick a template and its benefits, categories, and annual fee are pre-filled.

**Contributions are welcome.** If a card is missing or out of date, open a PR. See [CONTRIBUTING.md](.github/CONTRIBUTING.md) for guidelines and [TEMPLATE_REFERENCE.yaml](card_templates/TEMPLATE_REFERENCE.yaml) for the full schema.

Example (`card_templates/chase/sapphire_preferred/card.yaml`):

```yaml
name: Chase Sapphire Preferred
issuer: Chase
network: Visa
annual_fee: 95
currency: USD

benefits:
  bonus_categories:
    - category: Travel
      multiplier: 5x
      portal_only: true
    - category: Dining
      multiplier: 3x
  credits:
    - name: Hotel Credit
      amount: 50
      frequency: annual
      reset_type: cardiversary

tags:
  - travel
  - transferable-points
```

## Development

### Backend

```bash
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

### Frontend

```bash
cd frontend
bun install
bun run dev
```

### Tests

```bash
cd backend
CARD_TEMPLATES_DIR=../card_templates DATABASE_URL=sqlite:///test.db RATE_LIMIT_ENABLED=false pytest tests/ -v
```

```bash
cd frontend
bun run test
```

```bash
# Release-flow scripts (changelog.d/README.md), from the repository root
python3 -m unittest scripts/test_fragments.py
```

## License

MIT
