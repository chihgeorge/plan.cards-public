---
bump: minor
---
### Added
- Tell Claude what you used: the Claude connector has a second tool, `record_credit_usage`, that adds an amount to a credit's current period (a negative amount corrects an entry). Create the personal token with **Also let it record credit usage you report** ticked to allow it.
- Connected apps lists the last week's writes under each token.

### Changed
- A bank-sync statement credit and a usage entry landing at the same moment both count; before, one could overwrite the other.

### For contributors
- New table `mcp_audit_log` (migration `a7d3e9c1f584`): one row per write call, refused ones included; the daily cap of 20 calls per token counts them.
