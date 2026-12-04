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


if __name__ == "__main__":
    unittest.main()
