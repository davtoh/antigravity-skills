"""Unit tests for frontier-architect/scripts/retro_history.py."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_engine  # noqa: E402
import retro_history  # noqa: E402


class TestRetroHistory(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_record_dedupe_show_and_trend_escalation(self) -> None:
        rc1 = plan_engine.main([
            "retro-history", "record", "--date", "2026-12-01", "--scope", "retro_dec01_v3",
            "--cids", "14155c1b", "--findings", "subagent_overlap_reads", "plan_drift",
            "--steps-avg", "110.5", "--fails-avg", "2.0", "--notes", "v3 baseline",
        ], root=self.root)
        self.assertEqual(rc1, 0)
        # Second call with same scope is idempotent (no duplicate line)
        rc_dup = plan_engine.main([
            "retro-history", "record", "--date", "2026-12-01", "--scope", "retro_dec01_v3",
            "--cids", "14155c1b", "--findings", "subagent_overlap_reads",
        ], root=self.root)
        self.assertEqual(rc_dup, 0)
        self.assertEqual(len(retro_history.load_entries(self.root)), 1)

        rc2 = plan_engine.main([
            "retro-history", "record", "--date", "2026-12-02", "--scope", "retro_dec02_v4",
            "--cids", "288ff916", "31a3a16d", "--findings", "subagent_overlap_reads", "parallel_same_file_edit",
            "--steps-avg", "117.8", "--fails-avg", "1.1",
        ], root=self.root)
        self.assertEqual(rc2, 0)
        entries = retro_history.load_entries(self.root)
        self.assertEqual(len(entries), 2)

        trend = retro_history.compute_trend(entries, window=5)
        self.assertEqual(trend["frequencies"]["subagent_overlap_reads"], 2)
        self.assertEqual(len(trend["escalations"]), 1)
        self.assertEqual(trend["escalations"][0]["finding"], "subagent_overlap_reads")
        self.assertEqual(trend["escalations"][0]["count"], 2)

        # CLI show & trend --json exit 0 and return valid JSON
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(plan_engine.main(["retro-history", "trend", "--json"], root=self.root), 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["escalations"][0]["finding"], "subagent_overlap_reads")

    def test_record_fills_averages_from_audit_json(self) -> None:
        audit = self.root / "audit.json"
        audit.write_text(json.dumps([{"steps": 10, "total_failures": 0}, {"steps": 20, "total_failures": 2}, {"cid": "x", "missing": True}]), encoding="utf-8")
        argv = ["retro-history", "record", "--date", "2026-12-04", "--scope", "avg_from_audit", "--cids", "a", "b", "--audit-json", str(audit)]
        self.assertEqual(plan_engine.main(argv, root=self.root), 0)
        entry = retro_history.load_entries(self.root)[-1]
        self.assertEqual((entry["steps_avg"], entry["fails_avg"]), (15.0, 1.0))
        self.assertEqual(retro_history.audit_averages(str(self.root / "nope.json")), (None, None))

    def test_retrospective_learn_project_alias(self) -> None:
        args = plan_engine.build_parser().parse_args(["retrospective", "demo", "--learn-project", "Export window globals"])
        self.assertEqual(args.learn, "Export window globals")


if __name__ == "__main__":
    unittest.main()
