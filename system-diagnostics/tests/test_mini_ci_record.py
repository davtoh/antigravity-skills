#!/usr/bin/env python3
"""The record of the last full `ci --fast`: which runs count, and when it no longer covers the code."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout

from _regress_fixtures import SCRIPTS_DIR, RepoCase, commit, needs_git, write
import mini_ci
import mini_ci_record as rec
from test_mini_ci_checks import BAD, OK, parse


@needs_git
class TestFullRunRecord(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        write(self.root, rec.TOOL, "")
        write(self.root, "a.py", "x = 1\n")
        commit(self.root)

    def ci(self, *argv: str, steps: list[list[str]] | None = None) -> int:
        """A real `ci` run whose steps are replaced by trivial commands."""
        config = {"steps": [" ".join(f'"{t}"' for t in s) for s in steps or [OK]]}
        write(self.root, ".diagnostics/mini_ci.json", json.dumps(config))
        with redirect_stdout(io.StringIO()):
            return mini_ci.cmd_ci(parse("--root", str(self.root), *argv))

    def test_full_run_counts_until_code_changes(self) -> None:
        self.assertEqual(rec.status(self.root), "missing")
        self.assertEqual(self.ci("--fast"), 0)
        self.assertEqual(rec.status(self.root), "passed")
        write(self.root, "a.py", "x = 2\n")
        self.assertEqual(rec.status(self.root), "stale")

    def test_committing_the_tested_code_or_editing_the_plan_keeps_it_valid(self) -> None:
        write(self.root, "new.py", "y = 1\n")
        self.ci("--fast")
        write(self.root, ".TODO/plan.md", "- [x] done\n")
        self.assertEqual(rec.status(self.root), "passed")
        commit(self.root)
        self.assertEqual(rec.status(self.root), "passed")

    def test_a_failed_run_replaces_the_pass(self) -> None:
        self.ci("--fast")
        self.assertNotEqual(self.ci("--fast", steps=[BAD]), 0)
        self.assertEqual(rec.status(self.root), "failed")

    def test_partial_runs_are_not_recorded(self) -> None:
        for argv in (["--checks"], ["--dry-run"], ["--skip-lint"], ["--tests", "tests/none.py"]):
            self.ci(*argv)
            self.assertFalse((self.root / rec.RECORD).exists(), argv)

    def test_repo_without_the_tool_gets_no_file(self) -> None:
        (self.root / rec.TOOL).unlink()
        self.ci("--fast")
        self.assertFalse((self.root / rec.RECORD).exists())

    def test_damaged_record_counts_as_missing(self) -> None:
        for text in ("{", "[]", "{}"):
            write(self.root, rec.RECORD.as_posix(), text)
            self.assertEqual(rec.status(self.root), "missing", text)

    def test_script_prints_the_status_word(self) -> None:
        self.ci("--fast")
        res = subprocess.run([sys.executable, str(SCRIPTS_DIR / "mini_ci_record.py"), "--root", str(self.root)], capture_output=True, text=True)
        self.assertEqual((res.returncode, res.stdout.strip()), (0, "passed"))


if __name__ == "__main__":
    unittest.main()
