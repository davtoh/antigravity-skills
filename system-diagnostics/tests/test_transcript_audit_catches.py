"""Tests for audit_catch classification and unescalated-thrash suppression."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import transcript_checks as tc  # noqa: E402


class TestAuditCatchAndThrashFlags(unittest.TestCase):
    def test_ci_fast_and_regress_audit_findings_are_audit_catches(self) -> None:
        ci_out = "[mini-ci] Chrome: Google Chrome 159.0.8154.110\nCommand exited with code 1\n"
        self.assertEqual(tc.classify_result(ci_out, "DONE", "sh py.sh diagnose.py ci --root . --fast"), "audit_catch")
        ra_out = "| info | RA-DESCRIPTION-DRIFT-abc123 | contract-diff | app |\nCommand exited with code 1\n"
        self.assertEqual(tc.classify_result(ra_out, "DONE", "sh py.sh diagnose.py regress-audit HEAD --root ."), "audit_catch")
        clean_ra = "| - | none | - | - | - | no findings | - |\nCommand exited with code 1\n"
        self.assertEqual(tc.classify_result(clean_ra, "DONE", "sh py.sh diagnose.py regress-audit HEAD --root ."), "audit_catch")

    def test_plan_engine_verify_and_bg_unittest_failures_are_audit_catches(self) -> None:
        tdd = "FAILED (failures=1, skipped=2)\nCommand exited with code 1\n"
        self.assertEqual(tc.classify_result(tdd, "DONE", "sh py.sh plan_engine.py verify demo"), "audit_catch")
        self.assertEqual(tc.classify_result(tdd, "DONE", ""), "audit_catch")

    def test_runner_crash_stays_cmd_fail(self) -> None:
        crash = "ModuleNotFoundError: No module named 'foo'\nCommand exited with code 1\n"
        self.assertEqual(tc.classify_result(crash, "DONE", "sh py.sh diagnose.py ci --root . --fast"), "cmd_fail")

    def test_plan_only_edits_and_audit_samples_suppress_thrash_flag(self) -> None:
        base = {
            "steps": 120, "total_failures": 6, "failures": {"cmd_fail": 6},
            "subagents": [], "reads_after_subagent": 0, "parallel_same_file_edits": [],
            "repeated_reads": {}, "has_debug_retro": False, "is_debug_session": False,
            "has_commit_hint": True, "plan_mode_calls": 0, "tool_calls": {},
        }
        notes_plan: list[str] = []
        tc.append_row_notes({**base, "plan_only_edits": True, "failure_samples": ["s1", "s2", "s3"]}, "aaaa1111", notes_plan)
        self.assertFalse(any("unescalated thrash" in n for n in notes_plan))

        notes_audit: list[str] = []
        samples = [
            "step 1 cmd_fail (ci): [mini-ci] Chrome: 159",
            "step 2 cmd_fail (ra): | info | RA-DRIFT-1 | x | y |",
            "step 3 cmd_fail (ra): | - | none | - | - | - | no findings | - |",
            "step 4 cmd_fail (dx): diagnose.py: error: unrecognized arguments: -m",
        ]
        tc.append_row_notes({**base, "failure_samples": samples}, "bbbb2222", notes_audit)
        self.assertFalse(any("unescalated thrash" in n for n in notes_audit))

    def test_ruff_mypy_mini_ci_underscore_and_verbose_unittest_are_audit_catches(self) -> None:
        self.assertEqual(tc.classify_result("E501 line too long\nCommand exited with code 1\n", "DONE", "ruff check src/"), "audit_catch")
        self.assertEqual(tc.classify_result("error: Incompatible types\nCommand exited with code 1\n", "DONE", "mypy app/"), "audit_catch")
        self.assertEqual(tc.classify_result("[mini_ci] checks failed\nCommand exited with code 1\n", "DONE", "python run.py"), "audit_catch")
        ps_cmd = "python -m unittest `\n  -f `\n  discover -s tests"
        self.assertEqual(tc.classify_result("AssertionError: 1 != 2\nCommand exited with code 1\n", "DONE", ps_cmd), "audit_catch")
        verbose = ("test_ok ... ok\n" * 50) + "FAILED (failures=1)\nCommand exited with code 1\n"
        self.assertEqual(tc.classify_result(verbose, "DONE", "python -m unittest discover -v"), "audit_catch")

    def test_signature_guess_thrash_flag(self) -> None:
        base = {
            "steps": 30, "total_failures": 2, "failures": {"cmd_fail": 2},
            "subagents": [], "reads_after_subagent": 0, "parallel_same_file_edits": [],
            "repeated_reads": {}, "has_debug_retro": False, "is_debug_session": False,
            "has_commit_hint": True, "plan_mode_calls": 0, "tool_calls": {},
        }
        one_note: list[str] = []
        tc.append_row_notes({**base, "failure_samples": [
            "step 2 cmd_fail (python bench.py): TypeError: run() got an unexpected keyword argument 'mode'",
        ]}, "cccc3333", one_note)
        self.assertFalse(any("signature-guess-thrash" in n for n in one_note))

        two_notes: list[str] = []
        tc.append_row_notes({**base, "failure_samples": [
            "step 2 cmd_fail (python bench.py): TypeError: run() got an unexpected keyword argument 'mode'",
            "step 4 cmd_fail (probe_api.py): TypeError: fetch() missing 1 required positional argument: 'id'",
        ]}, "dddd4444", two_notes)
        self.assertTrue(any("signature-guess-thrash" in n for n in two_notes))


if __name__ == "__main__":
    unittest.main()
