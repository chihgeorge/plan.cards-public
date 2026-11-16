# Changelog

All notable changes to this fork are recorded here. Versions use four parts,
`MAJOR.MINOR.PATCH.MICRO`, read from the `VERSION` file at the repository root.
`/ship` bumps the version and moves the `## [Unreleased]` notes under the new
heading.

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
