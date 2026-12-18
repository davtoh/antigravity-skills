#!/usr/bin/env python3
"""``regress-audit --uncommitted``: staged, unstaged and untracked files are audited; the user's repo is untouched."""

import argparse
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

from _regress_fixtures import RepoCase, commit, git, needs_git, write
import regress_audit as ra
import regress_refs as refs

LONG_FN = "def big():\n" + "    x = 1\n" * 45


def audit(root, **kw) -> tuple[int, dict]:
    base = dict(branch=None, base=None, root=str(root), test_cmd=None, no_tests=True, timeout=60, json=True, uncommitted=True)
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(io.StringIO()):
        code = ra.cmd_regress_audit(argparse.Namespace(**{**base, **kw}))
    return code, json.loads(out.getvalue())


def kinds(report: dict) -> list[str]:
    return [f["kind"] for f in report["findings"]]


@needs_git
class TestUncommitted(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        write(self.root, "a.py", "x = 1\n")
        write(self.root, ".gitignore", "ignored.py\n")
        commit(self.root)
        git(self.root, "checkout", "-q", "-b", "feat")

    def test_default_mode_still_reads_commits_only(self) -> None:
        write(self.root, "a.py", LONG_FN)
        self.assertEqual(audit(self.root, uncommitted=False)[0], 0)

    def test_unstaged_staged_and_untracked_files_are_found(self) -> None:
        write(self.root, "a.py", LONG_FN)
        self.assertEqual(kinds(audit(self.root)[1]), ["new-long-function"])
        git(self.root, "add", "a.py")
        self.assertEqual(audit(self.root)[0], 1)
        write(self.root, "new.py", LONG_FN)
        self.assertEqual(len(audit(self.root)[1]["findings"]), 2)

    def test_ignored_and_deleted_files_are_left_out(self) -> None:
        write(self.root, "ignored.py", LONG_FN)
        (self.root / "a.py").unlink()
        code, report = audit(self.root)
        self.assertEqual((code, report["changed_units"]), (0, {"(repo)": {"added": [], "removed": ["a.py"], "modified": []}}))

    def test_index_branch_and_files_stay_as_they_were(self) -> None:
        write(self.root, "a.py", "x = 2\n")
        git(self.root, "add", "a.py")
        write(self.root, "a.py", "x = 3\n")
        write(self.root, "new.py", "y = 1\n")
        before = [git(self.root, *cmd) for cmd in (("status", "--porcelain"), ("diff", "--cached"), ("rev-parse", "HEAD"), ("for-each-ref",))]
        audit(self.root)
        after = [git(self.root, *cmd) for cmd in (("status", "--porcelain"), ("diff", "--cached"), ("rev-parse", "HEAD"), ("for-each-ref",))]
        self.assertEqual(before, after)

    def test_clean_tree_is_head_and_same_content_gives_same_id(self) -> None:
        head = git(self.root, "rev-parse", "HEAD")
        self.assertEqual(refs.snapshot_uncommitted(self.root, head), head)
        write(self.root, "a.py", "x = 2\n")
        first = refs.snapshot_uncommitted(self.root, head)
        self.assertNotEqual(first, head)
        self.assertEqual(first, refs.snapshot_uncommitted(self.root, head))

    def test_same_size_edit_in_the_second_of_the_last_index_write_is_seen(self) -> None:
        """Git re-reads such a file only while the index looks as old as the edit, so the copied index must keep its time."""
        git(self.root, "config", "core.trustctime", "false")  # ctime cannot be set from a test
        then = 1_600_000_000
        os.utime(self.root / "a.py", (then, then))
        head = commit(self.root)
        os.utime(self.root / ".git" / "index", (then, then))
        write(self.root, "a.py", "x = 2\n")
        os.utime(self.root / "a.py", (then, then))
        self.assertNotEqual(refs.snapshot_uncommitted(self.root, head), head)

    def test_tests_run_on_the_uncommitted_code(self) -> None:
        write(self.root, "test_x.py", "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n")
        commit(self.root)
        git(self.root, "branch", "-f", "main")
        write(self.root, "test_x.py", "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): self.fail('x')\n")
        _, report = audit(self.root, no_tests=False, test_cmd=f'"{sys.executable}" -m unittest')
        self.assertEqual(report["tests"]["delta"], "new failure")

    def test_another_branch_cannot_be_combined(self) -> None:
        code, report = audit(self.root, branch="main")
        self.assertEqual((code, report["error"]), (2, "bad-head"))


if __name__ == "__main__":
    unittest.main()
