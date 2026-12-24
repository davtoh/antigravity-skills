#!/usr/bin/env python3
"""When `ci --fast` may name an earlier full pass instead of running the suites again."""

from __future__ import annotations

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from _regress_fixtures import RepoCase, commit, needs_git, write
import mini_ci
import mini_ci_record as rec
from test_mini_ci_checks import BAD, parse

# Each run adds one letter to a file that git does not see.
COUNT = "import pathlib, unittest\nLOG = pathlib.Path('.diagnostics/ran')\nclass T(unittest.TestCase):\n    def test_a(self):\n"
RUN = COUNT + "        LOG.write_text((LOG.read_text() if LOG.exists() else '') + 'x')\n"
SUITE = ["-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"]


@needs_git
class TestReuse(RepoCase):
    """A full pass answers for a later run on the same code; everything else runs the suites again."""

    def setUp(self) -> None:
        super().setUp()
        write(self.root, ".gitignore", ".diagnostics/\n__pycache__/\n")
        write(self.root, rec.TOOL, "")
        write(self.root, "tests/test_a.py", RUN)
        write(self.root, ".diagnostics/mini_ci.json", json.dumps({"steps": [" ".join([f'"{sys.executable}"', *SUITE])]}))
        commit(self.root)
        self.chrome = "Google Chrome 131.0.6778.85"
        browser = mock.patch.object(rec, "chrome_version", side_effect=lambda: self.chrome)
        browser.start()
        self.addCleanup(browser.stop)
        self.node: str | None = "v18.20.8"
        node = mock.patch.object(rec, "node_version", side_effect=lambda: self.node)
        node.start()
        self.addCleanup(node.stop)

    def ci(self, *argv: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = mini_ci.cmd_ci(parse("--root", str(self.root), "--fast", "--jobs", "2", *argv))
        return code, buf.getvalue()

    def runs(self) -> int:
        return len((self.root / ".diagnostics/ran").read_text(encoding="utf-8"))

    def saved(self) -> dict:
        return json.loads((self.root / rec.RECORD).read_text(encoding="utf-8"))

    def test_same_code_is_not_run_again_and_the_run_is_named(self) -> None:
        self.assertEqual(self.ci()[0], 0)
        stamp = self.saved()["timestamp"]
        code, out = self.ci()
        self.assertEqual((code, self.runs()), (0, 1))
        self.assertIn(f"REUSED: the suites passed on this same code, Python, Chrome and Node at {stamp}", out)
        self.assertIn("TOTAL: 1 passed, 0 failed", out)
        self.assertEqual(self.saved()["timestamp"], stamp)

    def test_force_and_flake_hunting_always_run(self) -> None:
        self.ci()
        self.ci("--force")
        self.ci("--repeat", "2")
        self.ci("--simulate-ci-chrome")
        self.assertEqual(self.runs(), 5)

    def test_another_node_or_a_record_without_one_runs_again(self) -> None:
        self.ci()
        self.node = "v22.1.0"
        self.ci()
        self.assertEqual((self.runs(), self.saved()["node"]), (2, "v22.1.0"))
        self.node = None  # uninstalled: the Node tests would skip
        self.ci()
        self.ci()
        self.assertEqual(self.runs(), 3)
        write(self.root, rec.RECORD.as_posix(), json.dumps({k: v for k, v in self.saved().items() if k != "node"}))
        self.ci()
        self.assertEqual(self.runs(), 4)

    def test_other_code_chrome_python_or_suites_run_again(self) -> None:
        self.ci()
        write(self.root, "new.py", "x = 1\n")
        self.ci()
        self.assertEqual(self.runs(), 2)
        self.chrome = "Google Chrome 132.0.0.1"
        self.ci()
        self.assertEqual(self.runs(), 3)
        for key in ("python", "suites"):
            write(self.root, rec.RECORD.as_posix(), json.dumps({**self.saved(), key: "other"}))
            self.ci()
        self.assertEqual(self.runs(), 5)

    def test_flaky_failed_and_old_records_are_never_reused(self) -> None:
        write(self.root, "tests/test_a.py", RUN + "        self.assertGreater(len(LOG.read_text()), 1)\n")
        code, out = self.ci()
        self.assertEqual(code, 0)
        self.assertIn("1 flaky files", out)
        self.assertNotIn("REUSED", self.ci()[1])
        data = self.saved()
        self.assertTrue(data["reusable"], "the second run was clean")
        for bad in ({**data, "exit_code": 1}, {k: v for k, v in data.items() if k != "reusable"}):
            write(self.root, rec.RECORD.as_posix(), json.dumps(bad))
            self.assertNotIn("REUSED", self.ci()[1])

    def test_code_changed_while_the_tests_ran_is_not_reused(self) -> None:
        write(self.root, "tests/test_a.py", RUN + "        pathlib.Path('late.py').write_text(LOG.read_text())\n")
        self.ci()
        self.assertFalse(self.saved()["reusable"])

    def test_a_failed_check_still_fails_a_reused_run(self) -> None:
        self.ci()
        plan = ([BAD], [[sys.executable, *SUITE]])
        with mock.patch.object(mini_ci.mini_ci_checks, "build_fast_plan", return_value=plan):
            code, out = self.ci()
        self.assertNotEqual(code, 0)
        self.assertNotIn("REUSED", out)
        self.assertEqual((self.runs(), rec.status(self.root)), (1, "failed"))


if __name__ == "__main__":
    unittest.main()
