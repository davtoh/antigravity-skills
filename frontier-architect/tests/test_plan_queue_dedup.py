#!/usr/bin/env python3
"""Focused tests for tightened LEARN_QUEUE.md near-duplicate pruning and plan_checks messaging."""

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_checks
import plan_proposals
import plan_scaffold


class TestPlanQueueDedup(unittest.TestCase):
    def test_containment_prunes_subset_and_expanded_bullets(self) -> None:
        items = [
            "plan_checks.py prints 'about 10 s' for ci --checks, which actually took 2m16s during advance on this repo.",
            "plan_checks.py prints 'about 10 s' for ci --checks which took 2m41s; default verify timeout 180s/600s is too low for full 138-file system-diagnostics/tests inside ci --fast.",
            "ruff and mypy are not installed in Python so static_auditor skipped typecheck stages locally.",
        ]
        out = plan_scaffold.dedupe_near_identical(items)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0], items[0])
        self.assertEqual(out[1], items[2])

    def test_distinct_run_and_obs_ids_never_collapsed(self) -> None:
        items = [
            "Tracked run timeout (20261219-042517-80e142): 'ci' exited 124 (run `diagnose.py runs tail 20261219-042517-80e142`)",
            "Tracked run timeout (20261219-050000-abcdef): 'ci' exited 124 (run `diagnose.py runs tail 20261219-050000-abcdef`)",
        ]
        self.assertEqual(plan_proposals.dedupe_near_identical(items), items)

    def test_unrelated_bullets_preserved(self) -> None:
        items = [
            "Keep existing section headings intact in cli-reference.md for test_observation_docs.py.",
            "validate_skills.py scans gitignored local skill directories causing ci --fast failures.",
        ]
        self.assertEqual(plan_proposals.dedupe_near_identical(items), items)

    def test_plan_checks_message_no_longer_claims_about_10_s(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            diag = root / "system-diagnostics" / "scripts" / "diagnose.py"
            diag.parent.mkdir(parents=True)
            diag.write_text("", encoding="utf-8")
            buf = io.StringIO()
            with mock.patch.object(plan_checks, "_run", return_value=(0, "")), redirect_stdout(buf):
                status = plan_checks.run_checks(root)
            self.assertEqual(status, "passed")
            output = buf.getvalue()
            self.assertNotIn("about 10 s", output)
            self.assertIn("10 s to 3 min", output)


if __name__ == "__main__":
    unittest.main()
