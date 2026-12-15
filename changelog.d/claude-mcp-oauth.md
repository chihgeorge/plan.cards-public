---
bump: minor
---
### Added
- Connect claude.ai to plan.cards without a token: add a custom connector with the connector URL, sign in to plan.cards on the page Claude opens, choose whether it may also record credit usage, and allow it. The connection shows under Connected apps and can be revoked there. Clients that can send a header keep using personal tokens. If the backend is reached at a different address from the site, set `PUBLIC_URL` to the site's address.
