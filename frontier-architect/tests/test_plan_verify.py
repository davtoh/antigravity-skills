"""Tests for Windows ``sh <path>/py.sh`` normalization in ``plan_verify._normalize_verify_cmd``."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_verify  # noqa: E402


class TestNormalizeVerifyWindows(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()

    def test_rewrites_leading_sh_py_sh_to_py_cmd_on_windows(self) -> None:
        cmd = "sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py ci --root . --fast"
        with mock.patch.object(plan_verify.os, "name", "nt"):
            got = plan_verify._normalize_verify_cmd(cmd, self.root)
        self.assertEqual(
            got,
            r"frontier-architect\scripts\py.cmd system-diagnostics/scripts/diagnose.py ci --root . --fast",
        )

    def test_rewrites_quoted_sh_py_sh_on_windows(self) -> None:
        cmd = 'sh "frontier-architect/scripts/py.sh" -m unittest discover -s frontier-architect/tests'
        with mock.patch.object(plan_verify.os, "name", "nt"):
            got = plan_verify._normalize_verify_cmd(cmd, self.root)
        self.assertEqual(
            got,
            r'"frontier-architect\scripts\py.cmd" -m unittest discover -s frontier-architect/tests',
        )

    def test_leaves_non_py_sh_and_posix_unchanged(self) -> None:
        other = "sh scripts/other.sh --flag"
        py_cmd = "sh frontier-architect/scripts/py.sh -m unittest"
        with mock.patch.object(plan_verify.os, "name", "nt"):
            self.assertEqual(plan_verify._normalize_verify_cmd(other, self.root), other)
        with mock.patch.object(plan_verify.os, "name", "posix"):
            self.assertEqual(plan_verify._normalize_verify_cmd(py_cmd, self.root), py_cmd)


if __name__ == "__main__":
    unittest.main()
