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


if __name__ == "__main__":
    unittest.main()
