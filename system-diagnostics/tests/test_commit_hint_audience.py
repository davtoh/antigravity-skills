#!/usr/bin/env python3
"""Tests for ``commit_audience`` detection, fallback commit line, and interactive human prompt."""

import argparse
import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import commit_audience as audience  # noqa: E402
import commit_hint as ch  # noqa: E402

TESTS_DIR = str(Path(__file__).resolve().parent)
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)
from _regress_fixtures import RepoCase, commit, git, needs_git, write  # noqa: E402


class _Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


class TestAudience(unittest.TestCase):
    def _detect(self, env: dict[str, str], tty: bool, chosen: str | None = None) -> str:
        out = _Tty() if tty else io.StringIO()
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(sys, "stdout", out):
            return audience.detect(argparse.Namespace(for_audience=chosen))

    def test_detection_order(self) -> None:
        self.assertEqual(self._detect({"CLAUDECODE": "1"}, True, "human"), "human")  # --for wins
        self.assertEqual(self._detect({}, False, "agent"), "agent")
        self.assertEqual(self._detect({"CLAUDECODE": "1"}, True), "agent")
        self.assertEqual(self._detect({"FRONTIER_AGENT": "1"}, True), "agent")
        self.assertEqual(self._detect({"FRONTIER_AGENT": "0"}, True), "human")
        self.assertEqual(self._detect({}, True), "human")
        self.assertEqual(self._detect({}, False), "agent")

    def test_files_line(self) -> None:
        self.assertEqual(audience.files_line([(" M", "a.py"), ("??", "b.py"), ("A ", "c.py"), (" D", "d.py")]),
                         "files: 4 (2 new: b.py, c.py)")
        self.assertEqual(audience.files_line([(" M", "a.py")]), "files: 1")

    def test_commit_line_uses_diagnose_fallback_when_shim_missing(self) -> None:
        with mock.patch("commit_audience.shutil.which", return_value=None):
            self.assertEqual(audience.commit_line("abc123def456"), "commit: diagnose.py commit-hint --commit abc123def456")
        with mock.patch("commit_audience.shutil.which", return_value="/usr/local/bin/commit-hint"):
            self.assertEqual(audience.commit_line("abc123def456"), "commit: commit-hint --commit abc123def456")


@needs_git
class TestHumanPrompt(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        git(self.root, "config", "core.hooksPath", str(self.root / ".git" / "hooks"))
        write(self.root, "s/a.py", "x = 1\n")
        commit(self.root, "base")
        write(self.root, "s/a.py", "x = 2\n")
        write(self.root, "s/b.py", "y = 1\n")

    def _ask(self, answer: str, env: dict[str, str] | None = None, **kw: object) -> tuple[int, str]:
        ns = argparse.Namespace(**{"root": str(self.root), "plan": None, "title": "t", "verify": "v", "json": False,
                                   "no_regress": True, "for_audience": "human", **kw})
        out, prompts = io.StringIO(), []
        stdin = _Tty(answer + "\n") if kw.get("tty", True) else io.StringIO(answer + "\n")
        reader = lambda text: prompts.append(text) or answer  # noqa: E731
        with mock.patch.dict(os.environ, env or {}), redirect_stdout(out), redirect_stderr(io.StringIO()), \
                mock.patch.object(sys, "stdin", stdin), mock.patch.object(ch, "push_status", return_value={}), \
                mock.patch.object(ch, "render", return_value=[]), \
                mock.patch("builtins.input", reader):
            code = ch.cmd_commit_hint(ns)
        return code, out.getvalue() + "".join(prompts)

    def test_y_commits_every_change(self) -> None:
        code, out = self._ask("y")
        self.assertEqual(code, 0, out)
        self.assertIn("feat(s): t\n\nVerification: v\n\nCommit 2 files (1 new) with this message? [y/e/N] ", out)
        self.assertNotIn("<<'EOF'", out)
        self.assertEqual(git(self.root, "status", "--porcelain", "--", ".", ":!.frontier"), "")

    def test_n_and_empty_answer_exit_0_without_committing(self) -> None:
        for answer in ("n", ""):
            with self.subTest(answer=answer):
                code, out = self._ask(answer)
                self.assertEqual(code, 0)
                self.assertIn("Not committed", out)
                self.assertEqual(git(self.root, "log", "--format=%s"), "base")

    def test_e_opens_the_editor_prefilled(self) -> None:
        editor = "printf 'Edited-By: stub\\n' >>"
        code, out = self._ask("e", env={"GIT_EDITOR": editor})
        self.assertEqual(code, 0, out)
        body = git(self.root, "log", "-1", "--format=%B")
        self.assertTrue(body.startswith("feat(s): t\n\nVerification: v\n"), body)  # prefilled with the hint
        self.assertTrue(body.endswith("Edited-By: stub"), body)  # and the editor's change kept

    def test_no_terminal_stdin_falls_back_to_the_agent_layout(self) -> None:
        code, out = self._ask("y", tty=False)
        self.assertEqual(code, 0)
        self.assertRegex(out, r"commit: (?:diagnose\.py )?commit-hint --commit ")
        self.assertNotIn("[y/e/N]", out)
        self.assertEqual(git(self.root, "log", "--format=%s"), "base")


if __name__ == "__main__":
    unittest.main()
