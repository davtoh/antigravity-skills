#!/usr/bin/env python3
"""``leak-scan --rewrite-kit`` and ``--check-kit`` on a temp repo with three stacked branches.

Every fixture is a made-up word; the private term must never appear in any printed output (it may sit in the kit files).
Tests that run ``git filter-repo`` skip when it is not installed.
"""

from __future__ import annotations

import argparse
import io
import os
import py_compile
import shutil
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock, skipUnless

_TESTS_DIR = str(Path(__file__).resolve().parent)
if _TESTS_DIR not in sys.path:
    sys.path.insert(0, _TESTS_DIR)

from _regress_fixtures import RepoCase, commit, git, needs_git, write
import leak_guard
import leak_rewrite
import leak_scan

TERM = "zorblax"
ENV = {leak_guard.ENV_VAR: TERM}
needs_filter_repo = skipUnless(shutil.which("git-filter-repo"), "git filter-repo not installed")


def parse(*argv: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    leak_scan.register_parser(parser.add_subparsers())
    return parser.parse_args(["leak-scan", *argv])


@needs_git
class Stack(RepoCase):
    """main <- feat-a (leaking file) <- feat-b (leaking message and author) <- feat-c (removes the leaking line)."""

    def setUp(self) -> None:
        super().setUp()
        write(self.root, ".gitignore", ".diagnostics/\n")
        write(self.root, "README.md", "intro\n")
        self.main = commit(self.root, "base")
        git(self.root, "checkout", "-q", "-b", "feat-a")
        write(self.root, "a.md", f"one\nthe {TERM} page\n")
        commit(self.root, "add a")
        git(self.root, "checkout", "-q", "-b", "feat-b")
        write(self.root, "b.md", "two\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", f"add b for {TERM}", f"--author={TERM} Person <z@example.test>")
        git(self.root, "checkout", "-q", "-b", "feat-c")
        write(self.root, "a.md", "one\n")
        commit(self.root, "drop the page")
        self.kit = self.root / ".diagnostics" / "kit"

    def _cmd(self, *argv: str) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, ENV), redirect_stdout(out), redirect_stderr(err):
            code = leak_scan.cmd_leak_scan(parse("--root", str(self.root), *argv))
        text = out.getvalue() + err.getvalue()
        self.assertNotIn(TERM, text)
        return code, text

    def _kit(self) -> tuple[int, str]:
        return self._cmd("--range", "main..feat-c", "--branches", "feat-a,feat-b,feat-c", "--rewrite-kit", str(self.kit))

    def _fill_and_run(self) -> None:
        rep = self.kit / "replacements.txt"
        rep.write_text(rep.read_text(encoding="utf-8").replace(f"#{TERM}==>FILL_IN", f"{TERM}==>placeholder"), encoding="utf-8")
        mm = self.kit / "mailmap"
        mm.write_text(mm.read_text(encoding="utf-8").replace("# Proper", "Proper"), encoding="utf-8")
        res = subprocess.run(["sh", str(self.kit / "run.sh")], capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_kit_files_hold_the_leaks_but_the_output_does_not(self) -> None:
        code, out = self._kit()
        self.assertEqual(code, 0, out)
        leaks = (self.kit / "leaks.txt").read_text(encoding="utf-8")
        self.assertIn(f"the {TERM} page", leaks)
        self.assertIn(f"#{TERM}==>FILL_IN", (self.kit / "replacements.txt").read_text(encoding="utf-8"))
        self.assertIn(f"# Proper Name <proper@example.test> {TERM} Person <z@example.test>", (self.kit / "mailmap").read_text(encoding="utf-8"))
        self.assertTrue(os.access(self.kit / "run.sh", os.X_OK))
        self.assertTrue((self.kit / "run_kit.py").is_file())
        py_compile.compile(str(self.kit / "run_kit.py"), doraise=True)
        self.assertIn("never commit it", out)

    def test_head_tip_without_branches_resolves_current_branch(self) -> None:
        code, out = self._cmd("--range", "main..HEAD", "--rewrite-kit", str(self.kit))
        self.assertEqual(code, 0, out)
        manifest = leak_rewrite.leak_kit_check.load_manifest(self.kit)
        self.assertEqual([b["name"] for b in manifest["branches"]], ["feat-c"])

    def test_merge_commit_in_range_is_refused(self) -> None:
        git(self.root, "checkout", "-q", "-b", "side", "main")
        write(self.root, "side.md", "side\n")
        commit(self.root, "side work")
        git(self.root, "checkout", "-q", "feat-c")
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge side", "side")
        code, out = self._cmd("--range", "main..HEAD", "--rewrite-kit", str(self.kit))
        self.assertEqual(code, 2)
        self.assertIn("merge commit", out)
        self.assertFalse(self.kit.exists())

    def test_first_commit_of_each_leak_is_recorded(self) -> None:
        self._kit()
        first = git(self.root, "rev-list", "--reverse", "main..feat-c").splitlines()[0][:12]
        self.assertTrue((self.kit / "leaks.txt").read_text(encoding="utf-8").startswith(first))

    def test_kit_outside_diagnostics_is_refused_and_repo_untouched(self) -> None:
        before = git(self.root, "rev-parse", "feat-c")
        code, out = self._cmd("--range", "main..feat-c", "--rewrite-kit", str(self.root / "kit"))
        self.assertEqual(code, 2)
        self.assertIn(".diagnostics", out)
        self.assertEqual(git(self.root, "rev-parse", "feat-c"), before)

    def test_last_branch_must_be_the_range_tip(self) -> None:
        code, out = self._cmd("--range", "main..feat-c", "--branches", "feat-a,feat-b", "--rewrite-kit", str(self.kit))
        self.assertEqual(code, 2)
        self.assertIn("not the tip", out)

    def test_branches_out_of_stack_order_are_refused(self) -> None:
        code, out = self._cmd("--range", "main..feat-c", "--branches", "feat-b,feat-a,feat-c", "--rewrite-kit", str(self.kit))
        self.assertEqual(code, 2)
        self.assertIn("does not sit on top", out)

    @needs_filter_repo
    def test_scrub_then_check_passes_and_leaves_the_repo_alone(self) -> None:
        before = git(self.root, "rev-parse", "feat-a", "feat-b", "feat-c")
        self._kit()
        self._fill_and_run()
        code, out = self._cmd("--check-kit", str(self.kit))
        self.assertEqual(code, 0, out)
        for name in ("count feat-a", "tree", "leaks feat-c", "am feat-b"):
            self.assertIn(name, out)
        self.assertNotIn("FAIL", out)
        self.assertEqual(git(self.root, "rev-parse", "feat-a", "feat-b", "feat-c"), before)
        self.assertTrue((self.kit / "scrubbed.bundle").is_file())
        self.assertEqual(len(list((self.kit / "patches" / "feat-b").glob("*.patch"))), 1)
        self.addCleanup(shutil.rmtree, Path((self.kit / "clone_path.txt").read_text(encoding="utf-8").strip()).parent, True)

    @needs_filter_repo
    def test_check_fails_when_the_draft_was_not_filled_in(self) -> None:
        self._kit()
        res = subprocess.run(["sh", str(self.kit / "run.sh")], capture_output=True, text=True, check=False)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.addCleanup(shutil.rmtree, Path((self.kit / "clone_path.txt").read_text(encoding="utf-8").strip()).parent, True)
        code, out = self._cmd("--check-kit", str(self.kit))
        self.assertEqual(code, 1)
        self.assertIn("FAIL  leaks feat-a", out)


@needs_git
class MergeCommits(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        write(self.root, "README.md", "intro\n")
        self.main = commit(self.root, "base")

    def _merge_with_leak(self) -> str:
        """Merge a clean side branch into a clean ``work`` branch; only the merge itself adds the term."""
        for name in ("side", "work"):
            git(self.root, "checkout", "-q", "-b", name, "main")
            write(self.root, f"{name}.md", f"{name}\n")
            commit(self.root, f"{name} work")
        git(self.root, "merge", "-q", "--no-ff", "--no-commit", "side")
        write(self.root, "side.md", f"side\nmerged {TERM}\n")
        return commit(self.root, "merge side")

    def test_collect_covers_a_merge_commit(self) -> None:
        sha = self._merge_with_leak()
        found = leak_rewrite.collect(self.root, "main..work", leak_guard.load_rules(self.root, ENV))
        self.assertEqual(found.lines, {f"merged {TERM}": (sha[:12], "side.md:2", f"{leak_guard.ENV_VAR}#1")})

    def test_check_kit_fails_when_a_term_remains_in_a_merge(self) -> None:
        self._merge_with_leak()
        manifest = {"branches": [{"name": "work", "base": self.main}]}
        results = leak_rewrite.leak_kit_check.check_leaks(self.root, manifest, {self.main: self.main}, leak_guard.load_rules(self.root, ENV))
        self.assertEqual([(r[0], r[1]) for r in results], [("FAIL", "leaks work")])


class Helpers(RepoCase):
    def test_find_matches_returns_the_matched_text_not_the_line(self) -> None:
        write(self.root, ".diagnostics/private_terms.txt", f"{TERM}\n")
        rules = leak_guard.load_rules(self.root, {})
        self.assertEqual([(r.rid, m) for r, m in leak_guard.find_matches(f"a {TERM.upper()} b", rules)], [("private_terms.txt:1", TERM.upper())])

    def test_patch_dir_flattens_slashes(self) -> None:
        self.assertEqual(leak_rewrite.leak_kit_check.patch_dir("feature/x y"), "feature__x__y")

    def test_replacements_are_sorted_longest_first(self) -> None:
        found = leak_rewrite.Findings(literals={"zor": ("r1", "a"), "zorblax": ("r2", "a"), "zorbla": ("r3", "a")})
        lines = [ln for ln in leak_rewrite._replacements(found).splitlines() if ln.startswith("#") and "==>" in ln]
        self.assertEqual(lines, ["#zorblax==>FILL_IN", "#zorbla==>FILL_IN", "#zor==>FILL_IN"])
