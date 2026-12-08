"""Tests for check_fragment.py: python3 -m unittest scripts/test_fragments.py"""

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import check_fragment  # noqa: E402
from check_fragment import fragment_body, fragment_bump, fragment_problems, parse_name_status  # noqa: E402

HEADER = "# Changelog\n\nOld header text.\n\n"
SECTIONS = "## [1.12.0.0] - 2026-12-07\n\n### Added\n- Old thing.\n"
GOOD = "---\nbump: patch\n---\n### Fixed\n- A fix.\n"


def check(changes, files, author=""):
    """files: {(rev, path): text}; rev is "base", "added" (fragments the branch added, as last written) or "head"."""
    return fragment_problems(
        changes,
        lambda rev, path: files.get((rev, path)),
        author,
        lambda rev: sorted(p for r, p in files if r == rev and p.startswith("changelog.d/")),
    )


class BumpVersion(unittest.TestCase):
    def test_each_part(self):
        bump_version = check_fragment.bump_version
        self.assertEqual(bump_version("1.12.0.0", "major"), "2.0.0.0")
        self.assertEqual(bump_version("1.12.3.4", "minor"), "1.13.0.0")
        self.assertEqual(bump_version("1.12.3.4", "patch"), "1.12.4.0")

    def test_refuses_three_parts(self):
        with self.assertRaises(ValueError):
            check_fragment.bump_version("1.12.0", "patch")


class Fragment(unittest.TestCase):
    def test_bump_and_body(self):
        self.assertEqual(fragment_bump(GOOD), "patch")
        self.assertEqual(fragment_body(GOOD), "### Fixed\n- A fix.")
        self.assertIsNone(fragment_bump("---\nbump: micro\n---\nx\n"))  # below the policy floor (patch)
        self.assertIsNone(fragment_bump("---\nbump: huge\n---\nx\n"))
        self.assertIsNone(fragment_bump("---\nbump:\nmajor\n---\nx\n"))  # the value must sit on the bump: line
        self.assertEqual(fragment_bump("---\r\nbump: minor\r\nissue: 5\r\n---\r\n- x\r\n"), "minor")  # CRLF

    def test_parse_name_status(self):
        self.assertEqual(parse_name_status("A\0a b.md\0M\0VERSION\0"), [("A", "a b.md"), ("M", "VERSION")])


class CheckFragment(unittest.TestCase):
    def test_good_pr_passes(self):
        self.assertEqual(check([("A", "changelog.d/x.md")], {("head", "changelog.d/x.md"): GOOD}), [])

    def test_needs_a_fragment_unless_dependabot(self):
        self.assertEqual(len(check([("M", "README.md")], {})), 1)
        self.assertEqual(check([("M", "README.md")], {}, "dependabot[bot]"), [])

    def test_fragment_rules(self):
        cases = {
            "---\nbump: huge\n---\n### Fixed\n- x\n": "patch|minor|major",
            "---\nbump: micro\n---\n### Fixed\n- x\n": "patch|minor|major",
            "---\nbump: patch\n---\n": "empty",
            "---\nbump: patch\n---\n## Heading\n- x\n": '"## "',
            "---\nbump: patch\n---\n```\n```\n## Heading\n": '"## "',  # after a closed fence it is a heading
        }
        for text, needle in cases.items():
            problems = check([("A", "changelog.d/x.md")], {("head", "changelog.d/x.md"): text})
            self.assertTrue(any(needle in p for p in problems), (text, problems))

    def test_heading_inside_a_code_block_is_allowed(self):
        text = "---\nbump: patch\n---\n### Fixed\n- x\n\n```markdown\n## an example\n```\n"
        self.assertEqual(check([("A", "changelog.d/x.md")], {("head", "changelog.d/x.md"): text}), [])

    def test_unclosed_code_block_is_refused(self):
        text = "---\nbump: patch\n---\n- x\n\n```\n## hidden\n"
        problems = check([("A", "changelog.d/x.md")], {("head", "changelog.d/x.md"): text})
        self.assertEqual(len(problems), 1)
        self.assertIn("close the code block", problems[0])

    def test_other_prs_fragments_are_locked(self):
        problems = check(
            [("A", "changelog.d/x.md"), ("M", "changelog.d/y.md"), ("D", "changelog.d/z.md")],
            {("head", "changelog.d/x.md"): GOOD},
        )
        self.assertEqual(len(problems), 2)
        self.assertIn("edits", problems[0])
        self.assertIn("deletes", problems[1])

    def test_readme_is_not_a_fragment(self):
        changes = [("A", "changelog.d/x.md"), ("M", "changelog.d/README.md")]
        self.assertEqual(check(changes, {("head", "changelog.d/x.md"): GOOD}), [])

    # Value: protects=only files directly in changelog.d/ are fragments (the ones gstack-restamp folds); fails_when=FRAGMENT widens to nested paths, so CI accepts a fragment the stamp never folds or locks a nested file; why_new=no test uses a nested path; seam=none; no_claim=symlinks
    def test_nested_file_is_not_a_fragment(self):
        changes = [("A", "changelog.d/sub/x.md"), ("M", "changelog.d/sub/y.md")]
        problems = check(changes, {("head", "changelog.d/sub/x.md"): GOOD})
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith("changelog.d/: add"), problems)

    def test_hand_edited_version_is_refused(self):
        files = {("head", "changelog.d/x.md"): GOOD, ("base", "VERSION"): "1.12.0.0\n", ("head", "VERSION"): "1.12.1.0\n"}
        problems = check([("A", "changelog.d/x.md"), ("M", "VERSION")], files)
        self.assertTrue(problems[0].startswith("VERSION"), problems)
        self.assertTrue(any(p.startswith("changelog.d/x.md: left unfolded") for p in problems), problems)

    def test_changelog_header_may_change_but_sections_may_not(self):
        changes = [("A", "changelog.d/x.md"), ("M", "CHANGELOG.md")]
        files = {("head", "changelog.d/x.md"): GOOD, ("base", "CHANGELOG.md"): HEADER + SECTIONS}
        files[("head", "CHANGELOG.md")] = "# Changelog\n\nNew header text.\n\n" + SECTIONS
        self.assertEqual(check(changes, files), [])
        files[("head", "CHANGELOG.md")] = HEADER + "## [1.12.1.0] - 2026-12-08\n\n- New.\n\n" + SECTIONS
        self.assertTrue(check(changes, files)[0].startswith("CHANGELOG.md"))

    # Value: protects=main() on a real git repo: merge base, -z diff, show() treating "absent at base" as None; fails_when=git calls/stderr regex/exit code break; why_new=other tests fake show() and changes; seam=none; no_claim=CI env wiring
    def test_main_against_a_real_git_repo(self):
        def run(*args):
            subprocess.run(args, check=True, capture_output=True, text=True)

        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                run("git", "init", "-q", "-b", "main")
                run("git", "config", "user.email", "t@example.com")
                run("git", "config", "user.name", "t")
                with open("VERSION", "w") as fh:
                    fh.write("1.12.0.0\n")
                run("git", "add", "VERSION")
                run("git", "commit", "-q", "-m", "base")
                run("git", "update-ref", "refs/remotes/origin/main", "HEAD")
                run("git", "checkout", "-q", "-b", "feature")
                os.mkdir("changelog.d")
                with open("changelog.d/feature.md", "w") as fh:
                    fh.write(GOOD)
                run("git", "add", "-A")
                run("git", "commit", "-q", "-m", "fragment")
                env = {"BASE_REF": "main", "HEAD_REF": "feature", "PR_AUTHOR": "someone"}
                out = io.StringIO()
                with unittest.mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out):
                    check_fragment.main()
                self.assertIn("feature follows the release flow (1 files changed)", out.getvalue())
                # CHANGELOG.md absent at the merge base: show() must return None, not raise.
                with open("CHANGELOG.md", "w") as fh:
                    fh.write(HEADER + SECTIONS)
                run("git", "add", "-A")
                run("git", "commit", "-q", "-m", "changelog")
                out = io.StringIO()
                with unittest.mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out):
                    with self.assertRaises(SystemExit) as exit_:
                        check_fragment.main()
                self.assertEqual(exit_.exception.code, 1)
                self.assertTrue(out.getvalue().startswith("CHANGELOG.md:"), out.getvalue())
            finally:
                os.chdir(cwd)


    # Value: protects=show() re-raises git failures other than "absent at this revision"; fails_when=the except widens to return None, so an unreadable file is judged as missing; why_new=the main() test only hits the absent case; seam=none (a real repo with a missing blob); no_claim=exact git wording across versions
    def test_main_raises_on_other_git_failures(self):
        def run(*args):
            return subprocess.run(args, check=True, capture_output=True, text=True).stdout

        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                run("git", "init", "-q", "-b", "main")
                run("git", "config", "user.email", "t@example.com")
                run("git", "config", "user.name", "t")
                run("git", "commit", "-q", "--allow-empty", "-m", "base")
                run("git", "update-ref", "refs/remotes/origin/main", "HEAD")
                os.mkdir("changelog.d")
                with open("changelog.d/feature.md", "w") as fh:
                    fh.write(GOOD)
                run("git", "add", "-A")
                run("git", "commit", "-q", "-m", "fragment")
                blob = run("git", "rev-parse", "HEAD:changelog.d/feature.md").strip()
                os.remove(os.path.join(".git", "objects", blob[:2], blob[2:]))
                env = {"BASE_REF": "main", "HEAD_REF": "feature", "PR_AUTHOR": "someone"}
                with unittest.mock.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaises(subprocess.CalledProcessError):
                        check_fragment.main()
            finally:
                os.chdir(cwd)

    def test_missing_bump_reads_as_patch(self):
        self.assertEqual(fragment_bump("### Fixed\n- no front matter\n"), "patch")
        self.assertEqual(fragment_bump("---\nissue: 5\n---\n- x\n"), "patch")
        text = "### Fixed\n- written by /gstack-ship, no bump: line\n"
        self.assertEqual(check([("A", "changelog.d/x.md")], {("head", "changelog.d/x.md"): text}), [])


STAMP_CHANGES = [("M", "VERSION"), ("M", "CHANGELOG.md")]  # the PR's own fragment nets out: added, then folded


def stamp_files(version="1.12.1.0", bump="", sections=SECTIONS, leftover=False):
    """A gstack stamp at the head: the branch added the fragment ("added"), the head folded it."""
    fragment = (f"---\nbump: {bump}\n---\n" if bump else "") + "### Fixed\n- A fix.\n"
    files = {
        ("base", "VERSION"): "1.12.0.0\n",
        ("base", "CHANGELOG.md"): HEADER + SECTIONS,
        ("added", "changelog.d/x.md"): fragment,
        ("head", "changelog.d/README.md"): "readme\n",
        ("head", "VERSION"): version + "\n",
        ("head", "CHANGELOG.md"): HEADER + f"## [{version}] - 2026-12-08\n\n### Fixed\n- A fix.\n\n" + sections,
    }
    if leftover:
        files[("added", "changelog.d/y.md")] = files[("head", "changelog.d/y.md")] = GOOD
    return files


class StampCommit(unittest.TestCase):
    def test_valid_stamp_passes(self):
        self.assertEqual(check(STAMP_CHANGES, stamp_files()), [])

    def test_wrong_version_fails(self):
        problems = check(STAMP_CHANGES, stamp_files(version="1.12.0.1"))
        self.assertTrue(any(p.startswith("VERSION: 1.12.0.1") and "1.12.1.0" in p for p in problems), problems)

    def test_changed_base_section_fails(self):
        problems = check(STAMP_CHANGES, stamp_files(sections=SECTIONS.replace("Old thing", "Edited thing")))
        self.assertTrue(any(p.startswith("CHANGELOG.md") for p in problems), problems)

    def test_missing_new_section_fails(self):
        files = stamp_files()
        files[("head", "CHANGELOG.md")] = HEADER + SECTIONS
        self.assertTrue(check(STAMP_CHANGES, files)[0].startswith("CHANGELOG.md"))

    def test_one_new_section_only_but_fenced_headings_are_fine(self):
        files = stamp_files()
        new = "## [1.12.1.0] - 2026-12-08\n\n### Fixed\n- A fix.\n\n"
        files[("head", "CHANGELOG.md")] = HEADER + new + "## [1.12.0.1] - 2026-12-08\n\n- B.\n\n" + SECTIONS
        self.assertTrue(check(STAMP_CHANGES, files)[0].startswith("CHANGELOG.md"))
        files[("head", "CHANGELOG.md")] = HEADER + new + "```\n## example\n```\n\n" + SECTIONS
        self.assertEqual(check(STAMP_CHANGES, files), [])

    def test_leftover_fragment_fails(self):
        problems = check(STAMP_CHANGES, stamp_files(leftover=True))
        self.assertTrue(any(p.startswith("changelog.d/y.md") for p in problems), problems)

    def test_major_fragment_yields_major(self):
        self.assertEqual(check(STAMP_CHANGES, stamp_files(version="2.0.0.0", bump="major")), [])
        self.assertTrue(check(STAMP_CHANGES, stamp_files(version="1.12.1.0", bump="major")))

    def test_stamp_must_fold_a_fragment(self):
        files = stamp_files()
        del files[("added", "changelog.d/x.md")]
        self.assertTrue(any("fold" in p for p in check(STAMP_CHANGES, files)))


STAMPED = HEADER + "## [1.12.1.0] - 2026-12-08\n\n### Fixed\n- A fix.\n\n" + SECTIONS


class StampOnARealRepo(unittest.TestCase):
    """main() on a real repo: a base on origin/main, then the commits each test makes on a feature branch."""

    def setUp(self):
        self.cwd = os.getcwd()
        self.dir = tempfile.TemporaryDirectory()
        os.chdir(self.dir.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.commit("base", {"VERSION": "1.12.0.0\n", "CHANGELOG.md": HEADER + SECTIONS})
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.git("checkout", "-q", "-b", "feature")

    def tearDown(self):
        os.chdir(self.cwd)
        self.dir.cleanup()

    def git(self, *args):
        return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout

    def commit(self, message, files, remove=()):
        for path, text in files.items():
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "w") as fh:
                fh.write(text)
        for path in remove:
            os.remove(path)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def check(self):
        """Runs main() on the feature head from a detached main checkout, as CI's merge ref does; the problems."""
        head = self.git("rev-parse", "HEAD").strip()
        self.git("checkout", "-q", "--detach", "main")
        env = {"BASE_REF": "main", "HEAD_REF": "feature", "HEAD_SHA": head, "PR_AUTHOR": "someone"}
        out = io.StringIO()
        try:
            with unittest.mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out):
                check_fragment.main()
        except SystemExit:
            pass
        finally:
            self.git("checkout", "-q", "feature")
        return [line for line in out.getvalue().splitlines() if not line.startswith("check_fragment:")]

    def stamp(self):
        self.commit("fragment", {"changelog.d/README.md": "readme\n", "changelog.d/feature.md": "### Fixed\n- A fix.\n"})
        self.commit("chore: release 1.12.1.0", {"VERSION": "1.12.1.0\n", "CHANGELOG.md": STAMPED},
                    remove=["changelog.d/feature.md"])

    # Value: protects=main() judges the PR head named by HEAD_SHA, not the checked-out commit (CI checks out the merge ref); fails_when=main() reads HEAD instead of HEAD_SHA; why_new=the other main() tests have HEAD at the PR head; seam=none; no_claim=GitHub's merge ref shape
    def test_reads_the_pr_head_from_head_sha(self):
        self.stamp()
        self.assertEqual(self.check(), [])

    # Value: protects=a commit on top of the stamp keeps the PR green; fails_when=the folded set is read from head^1, which is the stamp itself; why_new=every other stamp test has the stamp at the tip; seam=none; no_claim=merge commits on the branch
    def test_commit_after_the_stamp_passes(self):
        self.stamp()
        self.commit("docs: after the stamp", {"README.md": "more\n"})
        self.assertEqual(self.check(), [])

    # Value: protects=a second stamp commit (restamp after main moved) keeps the PR green; fails_when=the folded set is read from head^1; why_new=no test restamps; seam=none; no_claim=gstack-restamp's exact rewrite
    def test_second_stamp_commit_passes(self):
        self.stamp()
        self.commit("chore: release 1.12.1.0", {"CHANGELOG.md": STAMPED.replace("2026-12-08", "2026-12-09")})
        self.assertEqual(self.check(), [])

    def test_stamp_that_folds_nothing_fails(self):
        self.commit("chore: release 1.12.1.0", {"VERSION": "1.12.1.0\n", "CHANGELOG.md": STAMPED})
        self.commit("docs: after the stamp", {"README.md": "more\n"})
        self.assertTrue(any("fold at least one" in p for p in self.check()))


if __name__ == "__main__":
    unittest.main()
