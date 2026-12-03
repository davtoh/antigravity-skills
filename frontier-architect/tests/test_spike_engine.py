"""Unit tests for frontier-architect/scripts/spike_engine.py."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_engine  # noqa: E402
import spike_engine  # noqa: E402


class TestSpikeEngine(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_cli(self, *argv: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = plan_engine.main(["spike", *argv], root=self.root)
        return rc, buf.getvalue()

    def spike_path(self, slug: str, name: str) -> Path:
        return self.root / ".frontier" / "spikes" / slug / name

    def init(self, slug: str = "yjs_rn") -> None:
        rc, _ = self.run_cli("init", slug, "--sra", "Yjs applies 100KB update under 50ms")
        self.assertEqual(rc, 0)

    def test_init_creates_state_and_six_line_spec_without_touching_todo(self) -> None:
        self.init()
        state = json.loads(self.spike_path("yjs_rn", "state.json").read_text(encoding="utf-8"))
        self.assertEqual((state["status"], state["verdict"]), ("active", None))
        spec = self.spike_path("yjs_rn", "SPIKE_SPEC.md").read_text(encoding="utf-8")
        self.assertEqual(sum(1 for ln in spec.splitlines() if ln[:2] in {f"{i}." for i in range(1, 7)}), 6)
        self.assertNotIn("\r", spec)
        self.assertFalse((self.root / ".TODO").exists())

    def test_duplicate_slug_rejected_and_original_untouched(self) -> None:
        self.init()
        before = self.spike_path("yjs_rn", "state.json").read_text(encoding="utf-8")
        rc, out = self.run_cli("init", "yjs_rn", "--sra", "other")
        self.assertEqual(rc, 1)
        self.assertIn("already exists", out)
        self.assertEqual(self.spike_path("yjs_rn", "state.json").read_text(encoding="utf-8"), before)

    def test_list_and_status_json(self) -> None:
        self.init("a_spike")
        self.init("b_spike")
        rc, out = self.run_cli("list")
        self.assertEqual(rc, 0)
        self.assertIn("SPIKES: active=2 closed=0 promoted=0 stale=0", out)
        self.assertIn("a_spike", out)
        rc, out = self.run_cli("status", "--json")
        data = json.loads(out)
        self.assertEqual(rc, 0)
        self.assertEqual(data["counts"]["active"], 2)
        rc, out = self.run_cli("status", "a_spike", "--json")
        self.assertEqual(json.loads(out)["slug"], "a_spike")

    def test_status_empty_workspace_creates_nothing(self) -> None:
        rc, out = self.run_cli("status")
        self.assertEqual(rc, 0)
        self.assertIn("active=0", out)
        self.assertFalse((self.root / ".frontier").exists())

    def test_verdict_all_results_close_spike_and_write_file(self) -> None:
        for result in spike_engine.RESULTS:
            slug = f"s_{result}"
            self.init(slug)
            rc, _ = self.run_cli("verdict", slug, "--result", result, "--measured", "42ms", "--evidence", "log")
            self.assertEqual(rc, 0)
            state = json.loads(self.spike_path(slug, "state.json").read_text(encoding="utf-8"))
            self.assertEqual((state["status"], state["verdict"]), ("closed", result))
            verdict = self.spike_path(slug, "SPIKE_VERDICT.md").read_text(encoding="utf-8")
            self.assertIn(f"**Result**: {result}", verdict)
            self.assertIn("42ms", verdict)

    def test_verdict_rejects_unknown_closed_and_bad_result(self) -> None:
        rc, out = self.run_cli("verdict", "ghost", "--result", "pass")
        self.assertEqual(rc, 1)
        self.assertIn("unknown SPIKE", out)
        self.init()
        self.run_cli("verdict", "yjs_rn", "--result", "pass")
        rc, out = self.run_cli("verdict", "yjs_rn", "--result", "fail")
        self.assertEqual(rc, 1)
        self.assertIn("already closed", out)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.run_cli("verdict", "yjs_rn", "--result", "maybe")

    def test_stale_detection_only_for_overdue_active_spikes(self) -> None:
        self.init("old")
        self.init("done")
        self.run_cli("verdict", "done", "--result", "pass")
        later = datetime.now(timezone.utc) + timedelta(days=spike_engine.DEFAULT_TIMEBOX_DAYS + 1)
        summary = spike_engine.summarize(self.root, now=later)
        self.assertEqual(summary["stale"], ["old"])
        self.assertEqual(spike_engine.summarize(self.root)["stale"], [])


if __name__ == "__main__":
    unittest.main()
