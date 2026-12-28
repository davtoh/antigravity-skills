import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_stages  # noqa: E402
import run_state  # noqa: E402
import static_auditor  # noqa: E402


class AuditStagesTests(unittest.TestCase):
    def test_tool_missing_reports_skipped_not_pass(self) -> None:
        with patch("subprocess.run", return_value=MagicMock(returncode=1)):
            with tempfile.TemporaryDirectory() as d:
                code, logs = static_auditor.run_static_typecheckers(Path(d).resolve(), "python")
        self.assertEqual(code, 0)
        self.assertTrue(any("SKIPPED (tool missing)" in ln for ln in logs))
        self.assertFalse(any("PASS" in ln for ln in logs))

    def _summary(self, missing: tuple[str, ...], name: str = "a.py") -> tuple[str, dict]:
        """Summary line and JSON report of an audit where the *missing* tools are not installed."""
        def fake(cmd, *a, **k):
            return MagicMock(returncode=int(any(tool in cmd for tool in missing)), stdout="", stderr="")
        with tempfile.TemporaryDirectory() as d, patch("subprocess.run", side_effect=fake):
            target = Path(d).resolve() / name
            target.write_text("A = 1\n", encoding="utf-8")
            outs = []
            for as_json in (False, True):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(static_auditor.cmd_audit(target, "python", argparse.Namespace(json=as_json)), 0)
                outs.append(buf.getvalue())
        return next(ln for ln in outs[0].splitlines() if ln.startswith("Audit Result:")), json.loads(outs[1])

    def test_summary_line_names_the_checks_that_did_not_run(self) -> None:
        cases = {("ruff", "mypy"): "PASS (lint and types not run)", ("ruff",): "PASS (lint not run)", ("mypy",): "PASS (types not run)", (): "PASS"}
        for missing, expected in cases.items():
            line, report = self._summary(missing)
            self.assertEqual(line, f"Audit Result: {expected}")
            self.assertEqual((report["status"], len(report["not_run"])), ("PASS", len(missing)), "consumers compare status with PASS")
        self.assertEqual(self._summary(("ruff", "mypy"), "a.css")[0], "Audit Result: PASS", "no Python to check")

    def test_only_runs_single_stage(self) -> None:
        with patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="")) as m:
            with tempfile.TemporaryDirectory() as d:
                _, logs = static_auditor.run_static_typecheckers(Path(d).resolve(), "python", only="mypy")
        self.assertTrue(all("-m" in c.args[0] and "mypy" in c.args[0] for c in m.call_args_list))
        self.assertTrue(any("[mypy] PASS" in ln for ln in logs))
        self.assertFalse(any("[ruff]" in ln for ln in logs))

    def test_timeout_is_explicit(self) -> None:
        def boom(*a, **k):
            raise subprocess.TimeoutExpired(cmd="x", timeout=1)
        with patch("subprocess.run", side_effect=boom):
            with tempfile.TemporaryDirectory() as d:
                code, logs = static_auditor.run_static_typecheckers(Path(d).resolve(), "python", timeout=1)
        self.assertEqual(code, 1)
        self.assertTrue(any("TIMEOUT" in ln for ln in logs))

    def test_mypy_gets_explicit_package_bases(self) -> None:
        with patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="")) as m:
            with tempfile.TemporaryDirectory() as d:
                static_auditor.run_static_typecheckers(Path(d).resolve(), "python", only="mypy")
        self.assertTrue(any("--explicit-package-bases" in c.args[0] for c in m.call_args_list))

    def test_resolve_python_prefers_venv(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            exe = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            exe.parent.mkdir(parents=True)
            exe.write_text("", encoding="utf-8")
            self.assertEqual(audit_stages.resolve_python(root, "fallback"), str(exe))
            self.assertEqual(audit_stages.resolve_python(root / "nope", "fallback"), str(exe))

    def test_mark_stage_heartbeats_active_run(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            run = run_state.Run(Path(d).resolve(), "audit")
            run_state.ACTIVE = run
            try:
                audit_stages.mark_stage("ruff")
            finally:
                run_state.ACTIVE = None
            self.assertEqual(run_state.read_state(run.dir)["stage"], "ruff")

    def _linter_with(self, stdout: str, stderr: str) -> tuple[str, int, list[str]]:
        results = [MagicMock(returncode=0), MagicMock(returncode=2, stdout=stdout, stderr=stderr)]
        with patch("subprocess.run", side_effect=results):
            return audit_stages.run_linter("python", "ruff", [], Path.cwd(), lambda ln: ":" in ln, "lint issue")

    def test_stderr_only_error_is_surfaced_not_flagged_zero(self) -> None:
        status, rc, logs = self._linter_with("", "ruff failed\nCause: unknown rule selector `E9X`\n")
        self.assertEqual((status, rc), ("ERROR", 1))
        self.assertFalse(any("Flagged 0" in ln for ln in logs))
        self.assertTrue(any("stderr" in ln for ln in logs))
        self.assertTrue(any("unknown rule selector" in ln for ln in logs))

    def test_mypy_with_no_python_to_check_is_no_defect(self) -> None:
        def fake(cmd, *a, **k):
            if "--version" in cmd:
                return MagicMock(returncode=0, stdout="mypy 2.5.0")
            return MagicMock(returncode=2, stdout="", stderr="There are no .py[i] files in directory 'assets'\n")
        with tempfile.TemporaryDirectory() as d, patch("subprocess.run", side_effect=fake):
            code, logs = audit_stages.run_typecheck_stages(Path(d).resolve(), "python", only="mypy")
        self.assertEqual((code, logs), (0, ["[mypy] PASS: no Python files to check."]))
        self.assertEqual(static_auditor._checks_not_run(logs), [], "nothing was left unchecked")

    def test_unparsed_stdout_used_when_stderr_empty(self) -> None:
        status, _, logs = self._linter_with("usage error without colon\n", "")
        self.assertEqual(status, "ERROR")
        self.assertTrue(any("usage error without colon" in ln for ln in logs))

    def test_no_output_failure_is_explicit(self) -> None:
        status, rc, logs = self._linter_with("", "")
        self.assertEqual((status, rc), ("ERROR", 1))
        self.assertIn("no output", logs[0])

    def test_matched_stdout_still_flagged(self) -> None:
        status, _, logs = self._linter_with("a.py:1:1: F401 unused\n", "warn\n")
        self.assertEqual(status, "FLAGGED")
        self.assertIn("Flagged 1", logs[0])


if __name__ == "__main__":
    unittest.main()
