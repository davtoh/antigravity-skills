"""Tests for commit_hint_gate: regress-audit exit code -> CLEAN / FINDINGS / UNAVAILABLE."""

import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import commit_hint_gate as gate  # noqa: E402


def _proc(code: int) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess([], code, "", "")


class RegressTagTests(unittest.TestCase):
    def _tag(self, **kw: object) -> str:
        with mock.patch.object(gate.subprocess, "run", **kw):
            return gate.regress_tag(Path("."))

    def test_exit_codes_map_to_tags(self) -> None:
        self.assertEqual(self._tag(return_value=_proc(0)), "CLEAN")
        self.assertEqual(self._tag(return_value=_proc(1)), "FINDINGS")
        self.assertEqual(self._tag(return_value=_proc(2)), "UNAVAILABLE")

    def test_timeout_and_missing_engine_are_unavailable(self) -> None:
        self.assertEqual(self._tag(side_effect=subprocess.TimeoutExpired("x", 1)), "UNAVAILABLE")
        self.assertEqual(self._tag(side_effect=OSError("no python")), "UNAVAILABLE")

    def test_note_text(self) -> None:
        self.assertIn("FINDINGS", gate.tag_note("FINDINGS"))
        self.assertIn("UNAVAILABLE", gate.tag_note("UNAVAILABLE"))
        self.assertIn("unchanged", gate.tag_note("UNAVAILABLE"))


if __name__ == "__main__":
    unittest.main()
