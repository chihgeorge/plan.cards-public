# changelog.d

Each PR adds one file here, `<branch-slug>.md`, instead of editing `VERSION` or the sections of `CHANGELOG.md`.
The body is exactly what the CHANGELOG section will hold (`### Added`, `### Fixed`, ...), with no `## ` heading
(the stamp writes `## [x]`). Front matter with a `bump:` line is needed only when the change raises more than PATCH:

```markdown
---
bump: minor
---
### Added
- ...
```

The version is MAJOR.MINOR.PATCH.MICRO. `.gstack/ship-policy.json` sets `"bump": "patch"`, so every release raises
at least PATCH. Pick the part by what the change is:

| `bump:` | When | 1.12.0.0 becomes |
|---|---|---|
| `major` | A milestone or an incompatible change (an old database or JSON export can no longer be read without a manual migration) | 2.0.0.0 |
| `minor` | A new feature users can see | 1.13.0.0 |
| `patch`, or no `bump:` line | A fix, an improvement, docs or config | 1.12.1.0 |

`bump: micro` is refused: the policy floor is PATCH, so a MICRO release never happens, and CI says so before the
stamp instead of leaving a different version in the CHANGELOG than the fragment named.

## Release flow

1. Add the fragment on your branch.
2. `/gstack-ship` restamps the branch with `gstack-restamp --next`: it folds every fragment here into one new
   `## [<version>] - <date>` CHANGELOG section above the newest one, raises `VERSION` by the highest of PATCH and
   the fragments' `bump:`, and deletes the fragments. If main moves before the merge, restamp again
   (`gstack-restamp --next --base main --pr <n> --expect-base <sha> --allow-repo-commands`) and push the stamp diff.
3. CI runs on the stamp commit.
4. `/land-and-deploy` merges the stamped head.

CI (the `changelog` job, `scripts/check_fragment.py`) accepts a PR in one of two shapes.

- **Unstamped:** it adds at least one fragment, leaves `VERSION` alone and leaves `CHANGELOG.md` alone from its first
  `## ` line on (the header text above it may change). It refuses an empty fragment, a `bump:` other than patch,
  minor or major, a `## ` heading or a code block left open, and a PR that deletes or edits another PR's unreleased
  fragment. A `dependabot[bot]` PR needs no fragment.
- **Stamped:** `VERSION` is the base version raised as above by the fragments the stamp folded (the ones at the merge
  base or added on the branch that the head no longer has, so commits after the stamp are fine), `CHANGELOG.md` has
  exactly one new `## [<version>] - <date>` section above the base's sections, which stay byte-identical, and no fragment is left here except this README.

Run the check locally with `BASE_REF=main python3 scripts/check_fragment.py`.
