#!/usr/bin/env python3
"""Tests for ``commit_hint`` (``diagnose.py commit-hint``): parsing, inference, and real-git CLI behaviour."""

import argparse
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import commit_hint as ch  # noqa: E402


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


class TestParseAndInfer(unittest.TestCase):
    def test_parse_skips_ignored_and_rename_origin(self) -> None:
        raw = " M a/x.py\0?? .frontier/q.md\0R  new.py\0old.py\0?? .TODO/p.md\0"
        self.assertEqual(ch.parse_porcelain_z(raw), [(" M", "a/x.py"), ("R ", "new.py"), ("??", ".TODO/p.md")])

    def test_type_inference(self) -> None:
        self.assertEqual(ch.infer_type_scope([(" M", "s/tests/test_a.py")])[0], "test")
        self.assertEqual(ch.infer_type_scope([(" M", "AGENTS.md"), ("??", ".TODO/x.md")])[0], "docs")
        self.assertEqual(ch.infer_type_scope([("??", "s/scripts/new.py")])[0], "feat")
        self.assertEqual(ch.infer_type_scope([(" M", "s/scripts/a.py"), (" M", "s/tests/test_a.py")]), ("fix", "s"))

    def test_build_hint_uses_plan_title_and_verify(self) -> None:
        hint = ch.build_hint([(" M", "s/a.py"), ("??", ".TODO/my_plan.md")], title="do it", verify="pytest -q")
        self.assertIn("(s): [my_plan] do it", hint.splitlines()[0])
        self.assertIn("Plan: .TODO/my_plan.md", hint)
        self.assertIn("Verification: pytest -q", hint)


class TestCliWithGit(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        _git(self.root, "init", "-q")

    def _run(self, **kw: object) -> tuple[int, str]:
        ns = argparse.Namespace(root=str(self.root), plan=None, title=None, verify=None, json=False, **kw)
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = ch.cmd_commit_hint(ns)
        return code, buf.getvalue()

    def test_clean_tree_returns_1(self) -> None:
        self.assertEqual(self._run()[0], 1)

    def test_dirty_tree_prints_hint_and_does_not_stage_or_commit(self) -> None:
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "m.py").write_text("x = 1\n", encoding="utf-8")
        code, out = self._run()
        self.assertEqual(code, 0)
        self.assertIn("=== Suggested Commit ===", out)
        self.assertIn("feat(pkg)", out)
        self.assertIn("pkg/m.py", out)
        status = subprocess.run(["git", "status", "--porcelain"], cwd=self.root, capture_output=True, text=True).stdout
        self.assertTrue(status.startswith("??"))

    def test_not_a_repo_returns_2(self) -> None:
        other = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(lambda: other.rmdir())
        ns = argparse.Namespace(root=str(other), plan=None, title=None, verify=None, json=False)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(ch.cmd_commit_hint(ns), 2)


if __name__ == "__main__":
    unittest.main()
