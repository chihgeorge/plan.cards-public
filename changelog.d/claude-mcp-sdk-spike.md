---
bump: minor
---
### Added
- Claude connector, read-only: with `MCP_ENABLED=true` (and any auth mode but open), the backend serves an MCP server at `/api/mcp` with one tool, `list_unused_credits`, which lists the credits with money left this period, soonest reset first, and flags credits on bank-synced cards. Claude signs in with a personal token you create under Connected apps in the account menu; it lasts 90 days, only its hash is stored, and changing your password, an auth mode change or deactivating the user stops it.

### Changed
- Backend dependencies: pydantic 2.14.4 and the official MCP Python SDK (`mcp` 2.3.0).
