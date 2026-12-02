#!/usr/bin/env python3
"""Tests for `mini_ci_flake.py` (matrix gap warning, stress env, repeat loop)."""

from __future__ import annotations

import argparse
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import mini_ci
import mini_ci_flake


class TestMatrix(unittest.TestCase):
    def test_parse_matrix_and_gap_warning(self) -> None:
        root = Path(tempfile.mkdtemp()).resolve()
        wf = root / ".github" / "workflows"
        wf.mkdir(parents=True)
        (wf / "ci.yml").write_text("matrix:\n  os: [ubuntu-latest, windows-latest]\n", encoding="utf-8")
        matrix = mini_ci_flake.parse_workflow_matrix(root)
        self.assertEqual(matrix, ["ubuntu-latest", "windows-latest"])
        warn = mini_ci_flake.matrix_gap_warning("Darwin", None, matrix)
        self.assertIn("macos", warn)
        self.assertIn("ubuntu-latest, windows-latest", warn)

    def test_parse_multiline_yaml_os_list_and_gap_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            wf = root / ".github" / "workflows"
            wf.mkdir(parents=True)
            (wf / "ci.yml").write_text(
                "strategy:\n  matrix:\n    os:\n      - ubuntu-latest # linux\n      - 'windows-latest'\n    python-version:\n      - '3.12'\n",
                encoding="utf-8",
            )
            matrix = mini_ci_flake.parse_workflow_matrix(root)
            self.assertEqual(matrix, ["ubuntu-latest", "windows-latest"])
            warn = mini_ci_flake.matrix_gap_warning("Darwin", None, matrix)
            self.assertIn("macos", warn)
            self.assertIsNone(mini_ci_flake.matrix_gap_warning("Darwin", "docker", matrix))

    def test_no_warning_when_covered_or_empty(self) -> None:
        self.assertIsNone(mini_ci_flake.matrix_gap_warning("Linux", None, ["ubuntu-latest"]))
        self.assertIsNone(mini_ci_flake.matrix_gap_warning("Darwin", "docker", ["ubuntu-latest"]))
        self.assertIsNone(mini_ci_flake.matrix_gap_warning("Darwin", None, []))
        self.assertEqual(mini_ci_flake.parse_workflow_matrix(Path(tempfile.mkdtemp()).resolve()), [])


class TestRepeatAndStress(unittest.TestCase):
    def test_repeat_stops_on_first_failure(self) -> None:
        calls: list[int] = []
        codes = iter([0, 3, 0])

        def run_once() -> int:
            calls.append(1)
            return next(codes)

        with redirect_stdout(io.StringIO()):
            self.assertEqual(mini_ci_flake.run_repeat(run_once, 5), 3)
        self.assertEqual(len(calls), 2)

    def test_repeat_all_pass(self) -> None:
        with redirect_stdout(io.StringIO()):
            self.assertEqual(mini_ci_flake.run_repeat(lambda: 0, 3), 0)

    def test_stress_env_does_not_mutate_base(self) -> None:
        base = {"A": "1"}
        env = mini_ci_flake.stress_env(base)
        self.assertEqual(env["CI_SIMULATE_CHROME"], "1")
        self.assertNotIn("CI_STRESS", base)

    def test_cli_repeat_dry_run(self) -> None:
        root = Path(tempfile.mkdtemp()).resolve()
        parser = argparse.ArgumentParser()
        mini_ci.register_parser(parser.add_subparsers(dest="cmd"))
        args = parser.parse_args(["ci", "--path", str(root), "--fast", "--dry-run", "--repeat", "2", "--stress"])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(mini_ci.cmd_ci(args), 0)
        self.assertEqual(out.getvalue().count("repeat 1/2") + out.getvalue().count("repeat 2/2"), 2)


if __name__ == "__main__":
    unittest.main()
