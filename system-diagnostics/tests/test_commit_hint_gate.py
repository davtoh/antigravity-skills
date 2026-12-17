"""Tests for commit_hint_gate: regress-audit result -> tag, findings and what is still owed for each."""

import json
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


if __name__ == "__main__":
    unittest.main()
