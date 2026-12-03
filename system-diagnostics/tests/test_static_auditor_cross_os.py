#!/usr/bin/env python3
"""Tests for cross-OS AST smell detection in static_auditor / platform_smells."""

import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import static_auditor as sa


class TestCrossOsSmells(unittest.TestCase):
    def _audit_src(self, src: str) -> list[dict]:
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "sample.py"
            f.write_text(src, encoding="utf-8")
            return sa.audit_platform_smells(f)

    def test_flags_unguarded_posix_exec_bit(self) -> None:
        smells = self._audit_src("def f(p):\n    assert p.stat().st_mode & 0o100\n")
        self.assertEqual([s["type"] for s in smells], ["unguarded_posix_exec_bit"])

    def test_allows_guarded_posix_exec_bit_if_os_name(self) -> None:
        src = "import os\ndef f(p):\n    if os.name != 'nt':\n        assert p.stat().st_mode & 0o100\n"
        self.assertEqual(self._audit_src(src), [])

    def test_allows_guarded_posix_exec_bit_skipif_decorator(self) -> None:
        src = (
            "import sys, unittest\n"
            "@unittest.skipIf(sys.platform == 'win32', 'posix')\n"
            "def test_x(p):\n"
            "    assert p.stat().st_mode & 0o111\n"
        )
        self.assertEqual(self._audit_src(src), [])

    def test_flags_raw_read_bytes_size_assertion(self) -> None:
        smells = self._audit_src("def t(self, p):\n    self.assertLess(len(p.read_bytes()), 12000)\n")
        self.assertEqual([s["type"] for s in smells], ["raw_read_bytes_size_check"])

    def test_flags_raw_read_bytes_comparison(self) -> None:
        smells = self._audit_src("def t(p):\n    return len(p.read_bytes()) < 100\n")
        self.assertEqual([s["type"] for s in smells], ["raw_read_bytes_size_check"])

    def test_allows_lf_normalized_read_bytes_size_assertion(self) -> None:
        src = "def t(self, p):\n    self.assertLess(len(p.read_bytes().replace(b'\\r\\n', b'\\n')), 12000)\n"
        self.assertEqual(self._audit_src(src), [])


if __name__ == "__main__":
    unittest.main()
