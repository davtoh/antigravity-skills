#!/usr/bin/env python3
"""Local Mini-CI refreshes a stale ARCHITECTURE.md block; with `CI` set it stays a strict check."""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import mini_ci

STUB = '''import sys
from pathlib import Path
doc = Path("ARCHITECTURE.md")
if "--write" in sys.argv:
    doc.write_text("BEGIN GENERATED: arch-block fresh", encoding="utf-8")
    sys.exit(0)
sys.exit(1 if "stale" in doc.read_text(encoding="utf-8") else 0)
'''


def _workspace() -> Path:
    root = Path(tempfile.mkdtemp()).resolve()
    (root / "system-diagnostics" / "scripts").mkdir(parents=True)
    (root / "system-diagnostics" / "scripts" / "arch_block.py").write_text(STUB, encoding="utf-8")
    (root / "ARCHITECTURE.md").write_text("BEGIN GENERATED: arch-block stale", encoding="utf-8")
    return root


class TestArchRefresh(unittest.TestCase):
    def _run(self, root: Path, env: dict[str, str]) -> str:
        buf = io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(buf):
            mini_ci.refresh_arch_block(root, sys.executable, dict(os.environ))
        return buf.getvalue()

    def test_local_run_rewrites_and_says_so(self) -> None:
        root = _workspace()
        out = self._run(root, {})
        self.assertIn("refreshed", out)
        self.assertIn("fresh", (root / "ARCHITECTURE.md").read_text(encoding="utf-8"))

    def test_ci_env_stays_strict(self) -> None:
        root = _workspace()
        out = self._run(root, {"CI": "true"})
        self.assertEqual(out, "")
        self.assertIn("stale", (root / "ARCHITECTURE.md").read_text(encoding="utf-8"))

    def test_fresh_block_is_silent(self) -> None:
        root = _workspace()
        (root / "ARCHITECTURE.md").write_text("BEGIN GENERATED: arch-block ok", encoding="utf-8")
        self.assertEqual(self._run(root, {}), "")


if __name__ == "__main__":
    unittest.main()
