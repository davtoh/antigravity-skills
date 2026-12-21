import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import plan_verify  # noqa: E402


class ConsumeRunStateTests(unittest.TestCase):
    def test_picks_up_only_new_run_with_log(self):
        root = Path(tempfile.mkdtemp()).resolve()
        old = root / ".diagnostics" / "runs" / "old"
        old.mkdir(parents=True)
        (old / "state.json").write_text(json.dumps({"id": "old"}), encoding="utf-8")
        before = plan_verify._run_dirs(root)
        new = root / ".diagnostics" / "runs" / "new"
        new.mkdir()
        (new / "state.json").write_text(json.dumps({"id": "new", "status": "done", "exit_code": 0}), encoding="utf-8")
        (new / "output.log").write_text("Ran 3 tests\nOK\n", encoding="utf-8")
        got = plan_verify._consume_run_state(root, before)
        self.assertEqual(got["id"], "new")
        self.assertIn("Ran 3 tests", got["output"])

    def test_no_runs_returns_empty(self):
        root = Path(tempfile.mkdtemp()).resolve()
        self.assertEqual(plan_verify._consume_run_state(root, set()), {})

    def _mk_run(self, root, name, status, exit_code, log):
        d = root / ".diagnostics" / "runs" / name
        d.mkdir(parents=True)
        (d / "state.json").write_text(json.dumps({"id": name, "status": status, "exit_code": exit_code}), encoding="utf-8")
        (d / "output.log").write_text(log, encoding="utf-8")

    def test_multi_run_combines_logs_and_fails_on_any_bad_run(self):
        root = Path(tempfile.mkdtemp()).resolve()
        self._mk_run(root, "20260101-000000-aaaaaa", "timeout", 124, "Ran 2 tests in 0.1s\n\nOK\n")
        self._mk_run(root, "20260101-000001-bbbbbb", "done", 0, "Ran 3 tests in 0.1s\n\nOK\n")
        got = plan_verify._consume_run_state(root, set())
        self.assertEqual(got["id"], "20260101-000001-bbbbbb")
        self.assertEqual((got["status"], got["exit_code"]), ("timeout", 124))
        self.assertEqual(len(got["run_ids"]), 2)
        self.assertEqual(plan_verify._sum_test_counts(got["outputs"]), (5, 0))

    def test_cmd_verify_fails_when_any_run_failed(self):
        import argparse
        from unittest.mock import patch
        root = Path(tempfile.mkdtemp()).resolve()
        def fake_stream(*a, **k):
            self._mk_run(root, "20260101-000000-aaaaaa", "error", 2, "boom\n")
            self._mk_run(root, "20260101-000001-bbbbbb", "done", 0, "Ran 4 tests in 0.1s\n\nOK\n")
            return 0, "summary only"
        ns = argparse.Namespace(command="echo hi", plan=None, timeout=5)
        with patch.object(plan_verify, "_stream_verifier_process", side_effect=fake_stream), \
                patch("sys.stdout", new_callable=__import__("io").StringIO):
            rc = plan_verify.cmd_verify(root, ns)
        self.assertEqual(rc, 2)
        state = json.loads((root / ".frontier" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["verification_baseline"]["passed_tests"], 4)

    def test_timeout_marks_orphaned_running_run_as_timeout(self):
        import argparse
        from unittest.mock import patch
        root = Path(tempfile.mkdtemp()).resolve()
        def fake_stream(*a, **k):
            self._mk_run(root, "20260101-000002-cccccc", "running", None, "partial\n")
            return 124, "[TIMEOUT]"
        ns = argparse.Namespace(command="echo hi", plan=None, timeout=5)
        with patch.object(plan_verify, "_stream_verifier_process", side_effect=fake_stream), \
                patch("sys.stdout", new_callable=__import__("io").StringIO):
            rc = plan_verify.cmd_verify(root, ns)
        self.assertEqual(rc, 124)
        st = json.loads((root / ".diagnostics" / "runs" / "20260101-000002-cccccc" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual((st["status"], st["stage"], st["exit_code"]), ("timeout", "timeout", 124))

    def test_default_timeout_bumps_for_full_ci_fast(self):
        import argparse
        ns = argparse.Namespace(timeout=180.0)
        self.assertEqual(plan_verify._resolve_timeout(ns, "py diagnose.py ci --root . --fast"), 900.0)
        self.assertEqual(plan_verify._resolve_timeout(ns, "py diagnose.py ci --root . --checks"), 180.0)
        self.assertEqual(plan_verify._resolve_timeout(argparse.Namespace(timeout=45.0), "py diagnose.py ci --root . --fast"), 45.0)
        self.assertEqual(plan_verify._resolve_timeout(argparse.Namespace(timeout=0), "py diagnose.py ci --root . --fast"), None)

    def test_timeout_env_overrides_when_cli_omitted(self):
        import argparse
        import os
        from unittest.mock import patch
        ns = argparse.Namespace(timeout=None)
        with patch.dict(os.environ, {"PLAN_VERIFY_TIMEOUT": "420"}, clear=False):
            self.assertEqual(plan_verify._resolve_timeout(ns, "py -m unittest"), 420.0)
            self.assertEqual(plan_verify._resolve_timeout(ns, "py diagnose.py ci --root . --fast"), 420.0)
        with patch.dict(os.environ, {"PLAN_VERIFY_TIMEOUT": "0"}, clear=False):
            self.assertIsNone(plan_verify._resolve_timeout(ns, "py -m unittest"))
        with patch.dict(os.environ, {"PLAN_VERIFY_TIMEOUT": "", "PLAN_VERIFY_FAST_TIMEOUT": "1200"}, clear=False):
            self.assertEqual(plan_verify._resolve_timeout(ns, "py -m unittest"), 180.0)
            self.assertEqual(plan_verify._resolve_timeout(ns, "py diagnose.py ci --root . --fast"), 1200.0)


if __name__ == "__main__":
    unittest.main()
