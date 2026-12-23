#!/usr/bin/env python3
"""The verify limit follows the last passing run, and the recorded totals are the real ones."""

import argparse
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import plan_verify  # noqa: E402
import plan_verify_limits as limits  # noqa: E402
from plan_state import load_json  # noqa: E402
from plan_test_counts import _parse_test_counts  # noqa: E402

FAST = "py diagnose.py ci --root . --fast"
UNIT = "py -m unittest"
NO_ENV = {"PLAN_VERIFY_TIMEOUT": "", "PLAN_VERIFY_FAST_TIMEOUT": ""}


class TestResolveLimit(unittest.TestCase):
    def limit(self, flag=None, command=UNIT, last=None, **env):
        with mock.patch.dict(os.environ, {**NO_ENV, **env}):
            return limits.resolve_limit(flag, command, last)

    def test_follows_the_last_passing_run_with_a_floor(self) -> None:
        self.assertEqual(self.limit(last=400.0), (1200, "3 times the last passing run, 400 s"))
        self.assertEqual(self.limit(command=FAST, last=400.0)[0], 1200)
        seconds, source = self.limit(last=20.0)
        self.assertEqual(seconds, 600.0)
        self.assertIn("minimum", source)

    def test_defaults_without_a_recorded_run(self) -> None:
        self.assertEqual(self.limit()[0], 600.0)
        self.assertEqual(self.limit(command=FAST)[0], 900.0)
        self.assertEqual(self.limit(command="py diagnose.py ci --root . --checks")[0], 600.0)

    def test_flag_then_env_win(self) -> None:
        self.assertEqual(self.limit(45.0, FAST, 400.0, PLAN_VERIFY_TIMEOUT="420"), (45.0, "--timeout"))
        self.assertEqual(self.limit(180.0, FAST)[0], 180.0)
        self.assertEqual(self.limit(None, FAST, 400.0, PLAN_VERIFY_TIMEOUT="420"), (420.0, "PLAN_VERIFY_TIMEOUT"))
        self.assertEqual(self.limit(None, FAST, None, PLAN_VERIFY_FAST_TIMEOUT="1200")[0], 1200.0)
        self.assertEqual(self.limit(None, UNIT, None, PLAN_VERIFY_FAST_TIMEOUT="1200")[0], 600.0)
        self.assertEqual(self.limit(PLAN_VERIFY_TIMEOUT="soon")[0], 600.0)

    def test_zero_disables(self) -> None:
        self.assertIsNone(self.limit(0)[0])
        self.assertIsNone(self.limit(PLAN_VERIFY_TIMEOUT="0")[0])


class TestVerifyRecords(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()

    def verify(self, code: str, timeout: float | None = None) -> tuple[int, str, str]:
        command = f'"{sys.executable}" -c "{code}"'
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.dict(os.environ, NO_ENV):
            rc = plan_verify.cmd_verify(self.root, argparse.Namespace(plan=None, command=command, timeout=timeout))
        return rc, out.getvalue(), command

    def test_only_a_passing_run_sets_the_next_limit(self) -> None:
        _, _, failing = self.verify("raise SystemExit(1)")
        self.assertIsNone(limits.last_duration(self.root, failing))
        _, _, passing = self.verify("pass")
        self.assertGreater(limits.last_duration(self.root, passing), 0)
        self.assertIn("the last passing run took", self.verify("pass")[1])

    def test_a_run_too_fast_to_measure_still_counts_as_passing(self) -> None:
        for seconds in (0.0, 0.04):
            limits.record_duration(self.root, UNIT, seconds)
            self.assertEqual(limits.last_duration(self.root, UNIT), 0.1)

    def test_timeout_message_names_the_limit_and_its_source(self) -> None:
        rc, out, _ = self.verify("import time; time.sleep(5)", timeout=0.3)
        self.assertEqual(rc, 124)
        self.assertIn("exceeded 0.3 s (limit from --timeout)", out)

    def test_ci_total_printed_only_to_the_stream_reaches_the_baseline(self) -> None:
        self.verify("print('[mini-ci] TOTAL: 2216 passed, 1 failed, 3 skipped')")
        baseline = load_json(self.root / ".frontier" / "state.json", {})["verification_baseline"]
        self.assertEqual((baseline["passed_tests"], baseline["failed_tests"]), (2216, 1))


class TestCounts(unittest.TestCase):
    def test_total_line_wins_over_quoted_logs(self) -> None:
        text = "    | Ran 9 tests in 1s\n    | \n    | FAILED (failures=2)\n[mini-ci] TOTAL: 8 passed, 2 failed, 0 skipped\n"
        self.assertEqual(_parse_test_counts(text), (8, 2))

    def test_several_unittest_summaries_are_summed(self) -> None:
        text = "Ran 5 tests in 1s\n\nOK\nRan 7 tests in 1s\n\nOK (skipped=1)\nFAILED (failures=1, errors=2, skipped=4)\n"
        self.assertEqual(_parse_test_counts(text), (12, 3))


if __name__ == "__main__":
    unittest.main()
