#!/usr/bin/env python3
"""A mypy run that stops before checking (exit 2) is an ERROR, never a finding."""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import audit_brief
import static_auditor

DUPLICATE = 'b/tests/__init__.py: error: Duplicate module named "tests" (also at "a/tests/__init__.py")'


class MypyBlockedTests(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.root = Path(self._td.name).resolve()

    def _mypy(self, returncode: int, stdout: str) -> tuple[int, list[str]]:
        results = [MagicMock(returncode=0, stdout="mypy 1.15.0"), MagicMock(returncode=returncode, stdout=stdout, stderr="")]
        with patch("subprocess.run", side_effect=results):
            return static_auditor.run_static_typecheckers(self.root, "python", only="mypy")

    def _assert_blocked(self, code: int, logs: list[str]) -> None:
        text = "\n".join(logs)
        self.assertEqual(code, 1)
        self.assertIn("[mypy] ERROR: exit 2", text)
        self.assertNotIn("Flagged", text)
        self.assertIn("nothing was checked", text)
        self.assertIn("Duplicate module named", text)
        self.assertIn("audit --path <folder>", text)
        self.assertEqual(audit_brief._linter_results({"typecheck_logs": logs}), ({}, ["mypy"]))

    def test_exit_2_is_an_error_that_names_the_blocking_line(self) -> None:
        self._assert_blocked(*self._mypy(2, DUPLICATE + "\n"))

    def test_exit_1_type_errors_stay_findings(self) -> None:
        code, logs = self._mypy(1, "a.py:1: error: Incompatible types\nb.py:2: error: Missing return\n")
        self.assertEqual(code, 1)
        self.assertIn("[mypy] Flagged 2 type error(s)", logs[0])
        self.assertEqual(audit_brief._linter_results({"typecheck_logs": logs}), ({"mypy": 2}, []))

    @unittest.skipUnless(importlib.util.find_spec("mypy"), "mypy is not installed")
    def test_two_tests_packages_block_the_real_mypy(self) -> None:
        for name in ("skill-a", "skill-b"):  # a hyphen is no package name, so both modules are called "tests"
            (self.root / name / "tests").mkdir(parents=True)
            (self.root / name / "tests" / "__init__.py").write_text("", encoding="utf-8")
        with patch("audit_stages.resolve_python", return_value=sys.executable):
            self._assert_blocked(*static_auditor.run_static_typecheckers(self.root, sys.executable, only="mypy"))


if __name__ == "__main__":
    unittest.main()
