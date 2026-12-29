#!/usr/bin/env python3
"""Tests for ``PlanEngineParser`` subcommand redirect hints."""

import io
import subprocess
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_engine  # noqa: E402


class TestSubcommandRedirects(unittest.TestCase):
    def _parse_error(self, argv: list[str]) -> tuple[int, str]:
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
            plan_engine.build_parser().parse_args(argv)
        return int(ctx.exception.code), err.getvalue()

    def test_commit_hint_variants_emit_concise_redirect(self) -> None:
        cases = [
            ["commit-hint"],
            ["commit-hint", "--root", ".", "--title", "demo"],
            ["--root", ".", "commit-hint", "--commit", "abcdef123456"],
            ["commit-hint", "--help"],
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                code, err = self._parse_error(argv)
                self.assertEqual(code, 2)
                self.assertIn("use diagnose.py commit-hint", err)
                self.assertNotIn("choose from", err)
                self.assertNotIn("usage:", err)
                self.assertEqual(len(err.strip().splitlines()), 1)

    def test_unknown_subcommand_and_flag_keep_default_argparse_error(self) -> None:
        code, err = self._parse_error(["unknown-subcmd"])
        self.assertEqual(code, 2)
        self.assertIn("invalid choice: 'unknown-subcmd'", err)
        self.assertNotIn("diagnose.py commit-hint", err)

        code_flag, err_flag = self._parse_error(["--commit-hint"])
        self.assertEqual(code_flag, 2)
        self.assertIn("unrecognized arguments: --commit-hint", err_flag)
        self.assertNotIn("use diagnose.py commit-hint", err_flag)

    def test_valid_subcommand_with_commit_hint_argument_is_not_intercepted(self) -> None:
        parser = plan_engine.build_parser()
        self.assertEqual(parser.parse_args(["status", "commit-hint"]).plan, "commit-hint")
        self.assertEqual(parser.parse_args(["lookup", "commit-hint"]).query, "commit-hint")

    def test_cli_subprocess_exits_2_with_redirect_on_stderr(self) -> None:
        res = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "plan_engine.py"), "commit-hint"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(res.returncode, 2)
        self.assertEqual(res.stdout, "")
        self.assertIn("plan_engine.py: error: 'commit-hint' is not a plan_engine.py subcommand; use diagnose.py commit-hint.", res.stderr)


if __name__ == "__main__":
    unittest.main()
