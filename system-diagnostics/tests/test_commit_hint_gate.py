"""Tests for commit_hint_gate: regress-audit result -> tag, findings and what is still owed for each."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import commit_hint_gate as gate  # noqa: E402

FOUND = {"id": "RA-X-123abc", "severity": "high", "detail": "big() is 50 lines", "evidence": {"file": "a.py"},
         "introduced_by": {"sha": "f" * 40, "subject": "grow big()", "author_date": "2026-01-02"}}
INFO = {**FOUND, "id": "RA-I-000000", "severity": "info"}


def _proc(code: int, out: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], code, out, "")


class RegressResultTests(unittest.TestCase):
    def _result(self, **kw: object) -> tuple:
        with mock.patch.object(gate.subprocess, "run", **kw) as run:
            result = gate.regress_result(Path("."))
        self.assertIn("--uncommitted", run.call_args.args[0])
        return result

    def test_exit_codes_map_to_tags(self) -> None:
        self.assertEqual(self._result(return_value=_proc(0)), ("CLEAN", []))
        self.assertEqual(self._result(return_value=_proc(1, json.dumps({"findings": [FOUND, INFO]}))), ("FINDINGS", [FOUND]))
        self.assertEqual(self._result(return_value=_proc(2)), ("UNAVAILABLE", []))

    def test_timeout_missing_engine_and_bad_output_are_unavailable(self) -> None:
        for kw in ({"side_effect": subprocess.TimeoutExpired("x", 1)}, {"side_effect": OSError("no python")}, {"return_value": _proc(1, "Traceback")}):
            self.assertEqual(self._result(**kw), ("UNAVAILABLE", []))


class ContractTests(unittest.TestCase):
    """The contract tests of changed skill docs and workflows, as Checks run them."""

    STEP = [["py", "parallel.py", "--root", ".", "s/tests/test_skill_evals.py"]]
    LOG = ("  FAILED s/tests/test_token_baseline.py (exit 1), log: x\n    | FAIL: test_load_sets_do_not_grow [continue]\n"
           "    | AssertionError: 10 not less than or equal to 9 : load_set:continue grew 9 -> 10\n    | FAILED (failures=1)\n")

    def _result(self, steps: list, **kw: object) -> tuple:
        with mock.patch.object(gate, "contract_step", return_value=steps), mock.patch.object(gate.subprocess, "run", **kw) as run:
            result = gate.contract_result(Path("."))
        self.assertEqual(run.called, bool(steps))
        return result

    def test_nothing_runs_when_no_doc_or_workflow_changed(self) -> None:
        self.assertEqual(self._result([]), (None, []))
        self.assertEqual(gate.contract_notes(None, []), [])

    def test_a_failure_is_a_warning_that_names_the_test_and_the_reason(self) -> None:
        tag, lines = self._result(self.STEP, return_value=_proc(1, self.LOG))
        self.assertEqual(tag, "FAILED")
        text = "\n".join(gate.contract_notes(tag, lines))
        self.assertIn("WARNING", text)
        self.assertIn("test_token_baseline.py", text)
        self.assertIn("load_set:continue grew 9 -> 10", text)
        self.assertNotIn("failures=1", text)

    def test_pass_timeout_and_no_python(self) -> None:
        self.assertEqual(self._result(self.STEP, return_value=_proc(0)), ("PASSED", []))
        for error in (subprocess.TimeoutExpired("x", 1), OSError("no python")):
            tag, lines = self._result(self.STEP, side_effect=error)
            self.assertEqual((tag, lines), ("UNAVAILABLE", []))
            self.assertIn("UNVERIFIED", gate.contract_notes(tag, lines)[0])


class GateNoteTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def _plan(self, rel: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"- [ ] fix {FOUND['id']}\n", encoding="utf-8")

    def _notes(self) -> str:
        return "\n".join(gate.gate_notes(self.root, "FINDINGS", [FOUND]))

    def test_clean_and_unavailable(self) -> None:
        self.assertEqual(gate.gate_notes(self.root, "CLEAN", []), ["# Regress-audit: CLEAN."])
        self.assertIn("unchanged", gate.gate_notes(self.root, "UNAVAILABLE", [])[0])

    def test_open_finding_shows_detail_origin_and_the_ask(self) -> None:
        text = self._notes()
        for part in (FOUND["id"], "a.py: big() is 50 lines", "grow big() (ffffffffff, 2026-01-02)", "OPEN", "1 open: fix each one"):
            self.assertIn(part, text)

    def test_recorded_finding_is_not_asked_for_again(self) -> None:
        self._plan(".TODO/b.md")
        text = self._notes()
        self.assertIn("recorded in .TODO/b.md", text)
        self.assertNotIn("open:", text)

    def test_archived_plan_is_not_a_record(self) -> None:
        self._plan(".TODO/archive/b.md")
        self.assertIn("OPEN", self._notes())


class EnvDebugRetroTests(unittest.TestCase):
    def test_antigravity_cid_preferred_with_agy_fallback(self) -> None:
        import transcript_auditor as ta
        row = {"is_debug_session": True, "has_debug_retro": False}
        with mock.patch.dict(os.environ, {"ANTIGRAVITY_CONVERSATION_ID": "primary-id", "AGY_CONVERSATION_ID": "fallback-id"}, clear=True), \
                mock.patch.object(ta, "default_brain_dir", return_value=Path("/tmp")), \
                mock.patch.object(ta, "audit_conversation", return_value=row) as audit:
            self.assertTrue(gate._env_debug_session_missing_retro())
            self.assertEqual(audit.call_args.args[1], "primary-id")
        with mock.patch.dict(os.environ, {"AGY_CONVERSATION_ID": "fallback-id"}, clear=True), \
                mock.patch.object(ta, "default_brain_dir", return_value=Path("/tmp")), \
                mock.patch.object(ta, "audit_conversation", return_value=row) as audit:
            self.assertTrue(gate._env_debug_session_missing_retro())
            self.assertEqual(audit.call_args.args[1], "fallback-id")


if __name__ == "__main__":
    unittest.main()
