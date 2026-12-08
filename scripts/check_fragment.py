"""Checks a pull request against the release flow (changelog.d/README.md).

A PR passes in one of two shapes:

- Unstamped: VERSION and the released CHANGELOG.md sections are unchanged (the header text above the first "## "
  line may change), and the PR adds at least one changelog.d/*.md fragment that has a body, no "## " heading and,
  if its front matter has a `bump:` line, one of patch|minor|major there. A dependabot[bot] PR needs no fragment.
- Stamped by gstack (`gstack-restamp --next`, run by /gstack-ship or before /land-and-deploy): VERSION is the base
  VERSION raised by the highest of patch and the folded fragments' `bump:`, CHANGELOG.md has one new top section
  `## [<that version>] - <date>` above the base's sections, which stay byte-identical, and changelog.d/ holds
  nothing but README.md. The folded fragments are the ones at the merge base or added on the branch that the head
  no longer has.

Run by CI on pull requests:

    BASE_REF=main HEAD_REF=<branch> HEAD_SHA=<PR head sha> PR_AUTHOR=<login> python scripts/check_fragment.py

HEAD_SHA defaults to HEAD; CI must pass it, because a pull_request run checks out the merge ref, not the PR head.
Compares the head with its merge base on origin/$BASE_REF. Prints one line per problem and exits 1 when there is any.
"""

import os
import re
import subprocess
import sys

# The policy bump (.gstack/ship-policy.json "bump": "patch") is the floor: gstack never stamps less than PATCH, so
# `bump: micro` would name a version that never happens. It is refused rather than read as patch, so the author
# learns that before the stamp instead of finding a different version in the CHANGELOG.
BUMPS = ["patch", "minor", "major"]
POLICY_BUMP = "patch"
FRAGMENT = re.compile(r"^changelog\.d/[^/]+\.md$")
FRONT = re.compile(r"^---\r?\n(.*?)\r?\n---(?:\r?\n|$)", re.S)


def parse_name_status(z):
    """Parses `git diff -z --name-status --no-renames`: NUL-separated status and path pairs, never C-quoted."""
    parts = z.split("\0")
    return [(parts[i], parts[i + 1]) for i in range(0, len(parts) - 1, 2)]


def fragment_body(text):
    """The body of a fragment: its text without the `---` front matter, trimmed."""
    return FRONT.sub("", text, count=1).strip()


def fragment_bump(text):
    """The fragment's `bump:`: the policy bump when there is no `bump:` line (what /gstack-ship writes), None when
    the line names no value or one outside BUMPS."""
    front = FRONT.match(text)
    line = front and re.search(r"^bump:(.*?)\r?$", front.group(1), re.M)
    if not line:
        return POLICY_BUMP
    value = line.group(1).strip()
    return value if value in BUMPS else None


def bump_version(version, part):
    """MAJOR.MINOR.PATCH.MICRO raised by one part; the parts after it reset to 0."""
    parts = [int(n) for n in version.strip().split(".")]
    if len(parts) != 4:
        raise ValueError(f"VERSION {version.strip()!r} is not MAJOR.MINOR.PATCH.MICRO")
    i = ["major", "minor", "patch", "micro"].index(part)
    return ".".join(str(n) for n in parts[:i] + [parts[i] + 1] + [0] * (3 - i))


def fence_states(body):
    """Yields (line, inside) per line of body: inside is True for a line in a ``` or ~~~ code block, fences included.
    A fence closes only on the same character, at least as long, with nothing after it."""
    fence = ""
    for line in re.split(r"\r?\n", body):
        f = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        f = f and f.group(1)
        if f and not fence:
            fence = f
            yield line, True
        elif f and f[0] == fence[0] and len(f) >= len(fence) and not line.strip()[len(f):]:
            fence = ""
            yield line, True
        else:
            yield line, bool(fence)


def released_sections(changelog):
    """CHANGELOG.md from its first "## " line on: the part a PR may not change."""
    m = re.search(r"^## ", changelog or "", re.M)
    return changelog[m.start():] if m else ""


def fragments(paths):
    return [p for p in paths if FRAGMENT.match(p) and p != "changelog.d/README.md"]


def stamp_problems(show, ls):
    """The head is a gstack stamp (VERSION changed): check it folded the fragments into the right version."""
    problems = []
    added = fragments(ls("added"))
    # Measured against the merge base, never head^1, so commits after the stamp (or a second stamp) still pass.
    folded = sorted(set(fragments(ls("base")) + added) - set(ls("head")))
    texts = {path: show("added" if path in added else "base", path) or "" for path in folded}
    bumps = [POLICY_BUMP]
    for path in folded:
        bump = fragment_bump(texts[path])
        if bump:
            bumps.append(bump)
        else:
            problems.append(f"{path}: the folded fragment's bump: is not one of {'|'.join(BUMPS)}")
    if not folded:
        problems.append("VERSION: a stamp must fold at least one changelog.d/ fragment; leave VERSION alone instead")
    want = bump_version(show("base", "VERSION") or "", max(bumps, key=BUMPS.index))
    got = (show("head", "VERSION") or "").strip()
    if got != want:
        problems.append(f"VERSION: {got} is not the base version raised by the folded fragments ({want})")
    base_sections = released_sections(show("base", "CHANGELOG.md"))
    head_sections = released_sections(show("head", "CHANGELOG.md"))
    new = head_sections[: len(head_sections) - len(base_sections)]
    if (
        not head_sections.endswith(base_sections)
        or not re.match(rf"## \[{re.escape(want)}\] - \d{{4}}-\d{{2}}-\d{{2}}\r?\n", new)
        or any(not inside and line.startswith("## ") for line, inside in list(fence_states(new))[1:])
    ):
        problems.append(
            f'CHANGELOG.md: a stamp adds exactly one "## [{want}] - <date>" section above the base\'s sections and '
            "leaves those unchanged"
        )
    for path in fragments(ls("head")):
        problems.append(f"{path}: left unfolded by the stamp; run gstack-restamp --next again")
    return problems


def fragment_problems(changes, show, author="", ls=lambda rev: []):
    """changes: (status, path) pairs against the merge base; show(rev, path): the text at "base" or "head", or
    of a fragment the branch added ("added", as last written), or None; ls(rev): the paths under changelog.d/ at
    "base" or "head", or the fragments added on the branch ("added")."""
    changed = {path for _, path in changes}
    if "VERSION" in changed:
        return stamp_problems(show, ls)
    problems = []
    if "CHANGELOG.md" in changed and released_sections(show("base", "CHANGELOG.md")) != released_sections(
        show("head", "CHANGELOG.md")
    ):
        problems.append(
            "CHANGELOG.md: only the header above the first \"## \" line may change; gstack-restamp writes the "
            "sections on the branch before the merge, so add a changelog.d/ fragment instead"
        )
    frags = [(s, p) for s, p in changes if p in fragments([p])]
    # Another PR's unreleased entry: only a stamp folds and deletes it.
    for status, path in frags:
        if status != "A":
            verb = "deletes" if status == "D" else "edits"
            problems.append(f"{path}: {verb} an unreleased fragment from another PR; add your own instead")
    added = [p for s, p in frags if s == "A"]
    for path in added:
        text = show("head", path) or ""
        body = fragment_body(text)
        if not body:
            problems.append(f"{path}: the fragment is empty")
        if any(not inside and line.startswith("## ") for line, inside in fence_states(body)):
            problems.append(f'{path}: no "## " heading (the stamp writes "## [x]"); use "### " instead')
        if list(fence_states(body + "\n."))[-1][1]:  # the added "." line is inside only when a block is left open
            problems.append(f"{path}: close the code block it opens (``` or ~~~); the stamp copies it into CHANGELOG.md")
        if not fragment_bump(text):
            problems.append(
                f"{path}: front matter bump: must be patch|minor|major, or leave the line out for patch "
                "(changelog.d/README.md)"
            )
    if not added and author != "dependabot[bot]":
        problems.append("changelog.d/: add a <branch-slug>.md fragment for this change (format in changelog.d/README.md)")
    return problems


def main():
    def git(*args):
        return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout

    head = os.environ.get("HEAD_SHA") or "HEAD"
    base = git("merge-base", f"origin/{os.environ.get('BASE_REF') or 'main'}", head).strip()
    revs = {"base": base, "head": head}
    changes = parse_name_status(git("diff", "-z", "--name-status", "--no-renames", base, head))

    def show(rev, path):
        if rev == "added":  # a fragment the branch added, as its last commit there wrote it
            rev_sha = git("log", "-1", "--format=%H", "--diff-filter=AM", "--no-renames", f"{base}..{head}", "--", path)
            return git("show", f"{rev_sha.strip()}:{path}")
        try:
            return git("show", f"{revs[rev]}:{path}")
        except subprocess.CalledProcessError as e:
            # Only "not at this revision" means absent; any other git failure must not pass silently.
            if re.search(r"does not exist in|exists on disk, but not in", e.stderr):
                return None
            raise

    def ls(rev):
        if rev == "added":
            log = git("log", "--diff-filter=A", "--no-renames", "--name-only", "-z", "--format=", f"{base}..{head}",
                      "--", "changelog.d/")
            return sorted({p.strip("\n") for p in log.split("\0") if p.strip("\n")})
        return [p for p in git("ls-tree", "-z", "--name-only", revs[rev], "changelog.d/").split("\0") if p]

    branch = os.environ.get("HEAD_REF") or git("rev-parse", "--abbrev-ref", "HEAD").strip()
    problems = fragment_problems(changes, show, os.environ.get("PR_AUTHOR", ""), ls)
    for p in problems:
        print(p)
    if problems:
        sys.exit(1)
    print(f"check_fragment: {branch} follows the release flow ({len(changes)} files changed)")


if __name__ == "__main__":
    main()
