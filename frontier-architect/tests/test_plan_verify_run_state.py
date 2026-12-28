import argparse
import io
import json
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import plan_verify  # noqa: E402

_DIAG_SCRIPTS = Path(__file__).resolve().parents[2] / "system-diagnostics" / "scripts"


class ConsumeRunStateTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()

    def _mk_run(self, name, status, exit_code, log, verify_id="mine"):
        d = self.root / ".diagnostics" / "runs" / name
        d.mkdir(parents=True)
        state = {"id": name, "status": status, "exit_code": exit_code}
        if verify_id:
            state["verify_id"] = verify_id
        (d / "state.json").write_text(json.dumps(state), encoding="utf-8")
        (d / "output.log").write_text(log, encoding="utf-8")

    def _state(self, name):
        return json.loads((self.root / ".diagnostics" / "runs" / name / "state.json").read_text(encoding="utf-8"))

    def _verify(self, fake_stream=None, command="echo hi"):
        ns = argparse.Namespace(command=command, plan=None, timeout=30)
        with patch("sys.stdout", new_callable=io.StringIO):
            if fake_stream is None:
                return plan_verify.cmd_verify(self.root, ns)
            with patch.object(plan_verify, "_stream_verifier_process", side_effect=fake_stream):
                return plan_verify.cmd_verify(self.root, ns)

    def test_picks_up_only_new_run_with_log(self):
        self._mk_run("old", "done", 0, "")
        before = plan_verify._run_dirs(self.root)
        self._mk_run("new", "done", 0, "Ran 3 tests\nOK\n")
        got = plan_verify._consume_run_state(self.root, before, "mine")
        self.assertEqual(got["run_ids"], ["new"])
        self.assertIn("Ran 3 tests", got["output"])

    def test_no_runs_returns_empty(self):
        self.assertEqual(plan_verify._consume_run_state(self.root, set(), "mine"), {})

    def test_multi_run_combines_logs_and_fails_on_any_bad_run(self):
        self._mk_run("20260101-000000-aaaaaa", "timeout", 124, "Ran 2 tests in 0.1s\n\nOK\n")
        self._mk_run("20260101-000001-bbbbbb", "done", 0, "Ran 3 tests in 0.1s\n\nOK\n")
        got = plan_verify._consume_run_state(self.root, set(), "mine")
        self.assertEqual(got["id"], "20260101-000001-bbbbbb")
        self.assertEqual((got["status"], got["exit_code"]), ("timeout", 124))
        self.assertEqual(len(got["run_ids"]), 2)
        self.assertEqual(plan_verify._sum_test_counts(got["outputs"]), (5, 0))

    def test_cmd_verify_fails_when_any_run_failed(self):
        def fake_stream(_cmd, _root, env, *_):
            own = env[plan_verify.VERIFY_ID_ENV]
            self._mk_run("20260101-000000-aaaaaa", "error", 2, "boom\n", own)
            self._mk_run("20260101-000001-bbbbbb", "done", 0, "Ran 4 tests in 0.1s\n\nOK\n", own)
            return 0, "summary only"
        self.assertEqual(self._verify(fake_stream), 2)
        state = json.loads((self.root / ".frontier" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["verification_baseline"]["passed_tests"], 4)

    def test_runs_started_beside_the_verifier_change_nothing(self):
        def fake_stream(*_):
            self._mk_run("20260101-000000-aaaaaa", "error", 2, "Ran 9 tests in 0.1s\n\nFAILED (failures=9)\n", None)
            self._mk_run("20260101-000001-bbbbbb", "error", 2, "boom\n", "another-verify")
            return 0, "Ran 4 tests in 0.1s\n\nOK\n"
        self.assertEqual(self._verify(fake_stream), 0)
        baseline = json.loads((self.root / ".frontier" / "state.json").read_text(encoding="utf-8"))["verification_baseline"]
        self.assertEqual((baseline["passed_tests"], baseline["failed_tests"]), (4, 0))
        self.assertNotIn("run_id", baseline)

    def test_timeout_marks_only_its_own_running_run(self):
        def fake_stream(_cmd, _root, env, *_):
            self._mk_run("20260101-000002-cccccc", "running", None, "partial\n", env[plan_verify.VERIFY_ID_ENV])
            self._mk_run("20260101-000003-dddddd", "running", None, "someone else\n", None)
            return 124, "[TIMEOUT]"
        self.assertEqual(self._verify(fake_stream), 124)
        st = self._state("20260101-000002-cccccc")
        self.assertEqual((st["status"], st["stage"], st["exit_code"]), ("timeout", "timeout", 124))
        self.assertEqual(self._state("20260101-000003-dddddd")["status"], "running")

    @unittest.skipUnless((_DIAG_SCRIPTS / "run_state.py").is_file(), "system-diagnostics is not next to this skill")
    def test_a_real_tracked_run_carries_the_id(self):
        """Both skills spell the variable and the state key on their own, so one real run checks that they agree."""
        script = self.root / "tracked.py"
        script.write_text(f"import sys\nfrom pathlib import Path\nsys.path.insert(0, {str(_DIAG_SCRIPTS)!r})\nimport run_state\n"
                          "run_state.run_tracked(Path.cwd(), 'demo', lambda run: 3)\n", encoding="utf-8", newline="\n")
        quote = (lambda p: f'"{p}"') if sys.platform == "win32" else shlex.quote
        self.assertEqual(self._verify(command=f"{quote(sys.executable)} {quote(str(script))}"), 3)


class TestStatusBaseline(unittest.TestCase):
    def test_status_prints_a_long_baseline_command_on_one_short_line(self):
        import plan_cli_output
        long = "python3 -m unittest " + " ".join(f"tests/test_{i}.py" for i in range(66)) + "\n  --verbose"
        line = plan_cli_output.baseline_line({"command": long, "last_exit_code": 0, "passed_tests": 700})
        self.assertLessEqual(len(line), 180)
        self.assertNotIn("\n", line)
        self.assertTrue(line.startswith("Baseline: python3 -m unittest tests/test_0.py"), line)
        self.assertTrue(line.endswith("… -> Exit: 0 (700 passed)"), line)
        short = plan_cli_output.baseline_line({"command": "make test", "last_exit_code": 1, "passed_tests": 0})
        self.assertEqual(short, "Baseline: make test -> Exit: 1 (0 passed)")


if __name__ == "__main__":
    unittest.main()
