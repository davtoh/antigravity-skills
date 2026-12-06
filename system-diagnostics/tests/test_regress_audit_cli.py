#!/usr/bin/env python3
"""End-to-end ``regress-audit`` CLI: JSON shape, exit codes, clean worktrees (``regress_audit``)."""

import argparse
import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

from _regress_fixtures import RepoCase, commit, git, needs_git, write
import regress_audit as ra

PASS = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n"
FAIL = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): self.fail('x')\n"


def args(root, **kw) -> argparse.Namespace:
    base = dict(branch=None, base=None, root=str(root), test_cmd=None, no_tests=False, timeout=60, json=True)
    return argparse.Namespace(**{**base, **kw})


def run(ns: argparse.Namespace) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = ra.cmd_regress_audit(ns)
    return code, out.getvalue(), err.getvalue()


@needs_git
class TestCli(RepoCase):
    def feature(self, head_test: str) -> None:
        write(self.root, "test_x.py", PASS)
        commit(self.root)
        git(self.root, "checkout", "-q", "-b", "feat")
        write(self.root, "test_x.py", head_test)
        commit(self.root)

    def test_new_failure_exit_1_and_worktrees_gone(self) -> None:
        self.feature(FAIL)
        cmd = f'"{sys.executable}" -m unittest'
        code, out, _ = run(args(self.root, test_cmd=cmd))
        report = json.loads(out)
        self.assertEqual((code, report["tests"]["delta"], report["profile"]["profile"]), (1, "new failure", "generic"))
        self.assertTrue(any(n["check"] == "eval-parity" for n in report["not_applicable"]))
        self.assertEqual(git(self.root, "worktree", "list").count("\n"), 0)

    def test_clean_run_exit_0(self) -> None:
        self.feature(PASS + "\n# tweak\n")
        code, out, _ = run(args(self.root, test_cmd=f'"{sys.executable}" -m unittest'))
        self.assertEqual((code, json.loads(out)["findings"]), (0, []))

    def test_no_test_command_is_unverified_not_pass(self) -> None:
        self.feature(PASS + "\n")
        code, out, _ = run(args(self.root))
        self.assertEqual(json.loads(out)["tests"]["status"], "UNVERIFIED")
        _, md, _ = run(args(self.root, json=False))
        self.assertIn("UNVERIFIED", md)
        self.assertIn("N/A (not a pass)", md)

    def test_bad_base_exit_2(self) -> None:
        self.feature(PASS + "\n")
        code, out, _ = run(args(self.root, base="no-such-ref"))
        self.assertEqual((code, json.loads(out)["error"]), (2, "bad-base"))
        code, _, err = run(args(self.root, base="no-such-ref", json=False))
        self.assertEqual(code, 2)
        self.assertIn("cannot resolve base", err)


if __name__ == "__main__":
    unittest.main()
