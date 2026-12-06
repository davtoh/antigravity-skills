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


class SpikeTestBase(unittest.TestCase):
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

    def close(self, slug: str, result: str) -> None:
        self.init(slug)
        self.run_cli("verdict", slug, "--result", result)


class TestSpikeInitAndStatus(SpikeTestBase):
    def test_init_creates_state_and_six_line_spec_without_touching_todo(self) -> None:
        self.init()
        state = json.loads(self.spike_path("yjs_rn", "state.json").read_text(encoding="utf-8"))
        self.assertEqual((state["status"], state["verdict"]), ("active", None))
        spec = self.spike_path("yjs_rn", "SPIKE_SPEC.md").read_text(encoding="utf-8")
        self.assertEqual(sum(1 for ln in spec.splitlines() if ln[:2] in {f"{i}." for i in range(1, 7)}), 6)
        self.assertNotIn("\r", spec)
        self.assertFalse((self.root / ".TODO").exists())
        self.assertTrue((self.root / ".frontier" / ".gitignore").is_file())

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


class TestSpikeVerdictAndStale(SpikeTestBase):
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


class TestSpikePromote(SpikeTestBase):
    def test_promote_pass_scaffolds_plan_and_marks_promoted(self) -> None:
        self.close("yjs_rn", "pass")
        rc, _ = self.run_cli("promote", "yjs_rn")
        self.assertEqual(rc, 0)
        plan = (self.root / ".TODO" / "yjs_rn_plan.md").read_text(encoding="utf-8")
        self.assertIn("- [ ] **", plan)
        self.assertIn(".frontier/spikes/yjs_rn/", plan)
        state = json.loads(self.spike_path("yjs_rn", "state.json").read_text(encoding="utf-8"))
        self.assertEqual((state["status"], state["promoted_plan"]), ("promoted", ".TODO/yjs_rn_plan.md"))
        rc, out = self.run_cli("promote", "yjs_rn")
        self.assertEqual(rc, 1)
        self.assertIn("already promoted", out)

    def test_promote_blocks_fail_active_unknown_and_force_overrides(self) -> None:
        self.close("bad", "fail")
        rc, out = self.run_cli("promote", "bad")
        self.assertEqual((rc, (self.root / ".TODO").exists()), (1, False))
        self.assertIn("--force", out)
        self.init("open_one")
        self.assertIn("still active", self.run_cli("promote", "open_one")[1])
        self.assertIn("unknown SPIKE", self.run_cli("promote", "ghost")[1])
        self.assertEqual(self.run_cli("promote", "bad", "--force")[0], 0)
        self.assertTrue((self.root / ".TODO" / "bad_plan.md").is_file())

    def test_promote_refuses_to_overwrite_existing_plan(self) -> None:
        self.close("dup", "pass")
        plan = self.root / ".TODO" / "dup_plan.md"
        plan.parent.mkdir()
        plan.write_text("keep", encoding="utf-8")
        rc, out = self.run_cli("promote", "dup")
        self.assertEqual((rc, plan.read_text(encoding="utf-8")), (1, "keep"))
        self.assertIn("refusing to overwrite", out)

    def test_plan_status_and_digest_surface_spikes(self) -> None:
        self.assertEqual(spike_engine.summary_lines(self.root), [])
        self.init("old")
        self.close("done", "pass")
        later = datetime.now(timezone.utc) + timedelta(days=30)
        lines = spike_engine.summary_lines(self.root, now=later)
        self.assertEqual(lines[0], "SPIKES: active=1 closed=1 promoted=0 stale=1")
        self.assertIn("old", lines[1])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            plan_engine.main(["plan-status", "--json"], root=self.root)
        self.assertEqual(json.loads(buf.getvalue())["spikes"]["counts"]["active"], 1)
        import plan_scaffold
        text = plan_scaffold.format_workspace_digest({"plans": [], "spikes": lines})
        self.assertIn("## SPIKE Portfolio", text)
        self.assertIn("SPIKES: active=1", text)


class TestSpikeEdgeCases(SpikeTestBase):
    def _write_state(self, slug: str, **over) -> None:
        self.init(slug)
        path = self.spike_path(slug, "state.json")
        state = json.loads(path.read_text(encoding="utf-8"))
        state.update(over)
        path.write_text(json.dumps(state), encoding="utf-8")

    def test_is_stale_handles_z_suffix_and_naive_timestamps(self) -> None:
        now = datetime(2026, 1, 20, tzinfo=timezone.utc)
        base = {"status": "active", "timebox_days": 7}
        self.assertTrue(spike_engine.is_stale({**base, "created": "2026-01-01T00:00:00Z"}, now))
        self.assertTrue(spike_engine.is_stale({**base, "created": "2026-01-01T00:00:00"}, now))
        self.assertFalse(spike_engine.is_stale({**base, "created": "2026-01-19T00:00:00Z"}, now))

    def test_is_stale_zero_timebox_and_bad_values(self) -> None:
        now = datetime(2026, 1, 2, tzinfo=timezone.utc)
        created = "2026-01-01T00:00:00+00:00"
        self.assertTrue(spike_engine.is_stale({"status": "active", "created": created, "timebox_days": 0}, now))
        self.assertFalse(spike_engine.is_stale({"status": "active", "created": created, "timebox_days": "x"}, now))
        self.assertFalse(spike_engine.is_stale({"status": "active", "created": 5}, now))

    def test_non_alphanumeric_slug_rejected_in_text_and_json(self) -> None:
        rc, out = self.run_cli("init", "!!!", "--sra", "x")
        self.assertEqual(rc, 1)
        self.assertIn("invalid slug", out)
        rc, out = self.run_cli("init", "___", "--sra", "x", "--json")
        self.assertEqual((rc, json.loads(out)), (1, {"error": "invalid slug"}))

    def test_malformed_state_is_ignored_not_fatal(self) -> None:
        self.init("good")
        bad = self.spike_path("bad", "state.json")
        bad.parent.mkdir(parents=True)
        for text in ("{not json", "[1, 2]", '{"no_slug": true}'):
            bad.write_text(text, encoding="utf-8")
            self.assertIsNone(spike_engine.load_state(self.root, "bad"))
            rc, out = self.run_cli("status", "--json")
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out)["counts"]["active"], 1)

    def test_json_errors_and_bare_spike_json(self) -> None:
        rc, out = self.run_cli("status", "ghost", "--json")
        self.assertEqual((rc, json.loads(out)), (1, {"error": "unknown SPIKE 'ghost'"}))
        rc, out = self.run_cli("verdict", "ghost", "--result", "pass", "--json")
        self.assertEqual((rc, "error" in json.loads(out)), (1, True))
        rc, out = self.run_cli("--json")
        self.assertEqual((rc, json.loads(out)["counts"]["active"]), (0, 0))

    def test_promote_does_not_double_plan_suffix(self) -> None:
        self.close("yjs_plan", "pass")
        rc, _ = self.run_cli("promote", "yjs_plan")
        self.assertEqual(rc, 0)
        self.assertTrue((self.root / ".TODO" / "yjs_plan.md").is_file())
        self.assertFalse((self.root / ".TODO" / "yjs_plan_plan.md").exists())

    def test_zero_timebox_flagged_stale_via_summary(self) -> None:
        self.run_cli("init", "now", "--sra", "x", "--timebox-days", "0")
        later = datetime.now(timezone.utc) + timedelta(seconds=5)
        self.assertEqual(spike_engine.summarize(self.root, now=later)["stale"], ["now"])


if __name__ == "__main__":
    unittest.main()
