"""Tests for workspace-scoped CID backfill and cross-repo integrity checks."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_digest as pd  # noqa: E402
import plan_engine  # noqa: E402

PLAN = "# Demo Plan\n\nTests: `pytest tests/`\n\n## Milestone 1: Core\n- [ ] **a.py**: add\n\n## Milestone 2: UI\n- [ ] **b.py**: add\n"


class TestBackfillWorkspaceScoping(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = (Path(self._tmp.name) / "ws").resolve()
        self.brain = Path(self._tmp.name) / "brain"
        (self.root / ".TODO").mkdir(parents=True)
        (self.root / ".TODO" / "demo.md").write_bytes(PLAN.encode("utf-8"))
        plan_engine.main(["init", ".TODO/demo.md"], root=self.root)

    def _write_transcript(self, cid: str, path_ref: str) -> None:
        log_dir = self.brain / cid / ".system_generated" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        steps = [
            {"type": "USER_INPUT", "created_at": "2026-12-19T04:00:00Z", "content": "start"},
            {"type": "PLANNER_RESPONSE", "created_at": "2026-12-19T04:05:00Z", "tool_calls": [
                {"name": "read_file", "args": {"Path": path_ref}},
            ]},
            {"type": "GENERIC", "created_at": "2026-12-19T04:20:00Z", "content": "ok"},
        ]
        (log_dir / "transcript.jsonl").write_bytes(("\n".join(json.dumps(s) for s in steps) + "\n").encode("utf-8"))

    def _write_retros(self, entries: list[dict]) -> Path:
        rpath = self.root / ".frontier" / "plans" / "demo" / "retrospectives.json"
        rpath.parent.mkdir(parents=True, exist_ok=True)
        rpath.write_bytes(json.dumps(entries).encode("utf-8"))
        return rpath

    def test_concurrent_overlap_picks_workspace_session_over_lex_first_foreign(self) -> None:
        self._write_transcript("4aaa0000-0000-0000-0000-000000000000", "/other/repo/app.py")
        self._write_transcript("fbbb0000-0000-0000-0000-000000000000", f"{self.root.as_posix()}/a.py")
        rpath = self._write_retros([
            {"milestone_index": 2, "timestamp": "2026-12-19T04:12:00+00:00", "token_efficiency_grade": "B",
             "tool_reliability_scores": {"overall": 5}},
        ])
        pd.build_digest(self.root, "demo", brain_dir=str(self.brain), backfill=True)
        saved = json.loads(rpath.read_text(encoding="utf-8"))
        self.assertEqual(saved[0]["cid"], "fbbb0000-0000-0000-0000-000000000000")

    def test_only_foreign_transcript_overlap_leaves_cid_unset(self) -> None:
        self._write_transcript("4aaa0000-0000-0000-0000-000000000000", "/other/repo/app.py")
        rpath = self._write_retros([
            {"milestone_index": 2, "timestamp": "2026-12-19T04:12:00+00:00", "token_efficiency_grade": "B",
             "tool_reliability_scores": {"overall": 5}},
        ])
        pd.build_digest(self.root, "demo", brain_dir=str(self.brain), backfill=True)
        saved = json.loads(rpath.read_text(encoding="utf-8"))
        self.assertFalse(saved[0].get("cid"))

    def test_sessions_jsonl_wins_over_timestamp_heuristic(self) -> None:
        self._write_transcript("4aaa0000-0000-0000-0000-000000000000", f"{self.root.as_posix()}/demo.md")
        self._write_transcript("fccc0000-0000-0000-0000-000000000000", f"{self.root.as_posix()}/b.py")
        ledger = self.root / ".frontier" / "sessions.jsonl"
        ledger.write_text(json.dumps({
            "v": 1, "plan": "demo", "milestone": 2, "event": "retrospective",
            "session_id": "fccc0000-0000-0000-0000-000000000000",
        }) + "\n", encoding="utf-8")
        rpath = self._write_retros([
            {"milestone_index": 2, "timestamp": "2026-12-19T04:12:00+00:00", "token_efficiency_grade": "B",
             "tool_reliability_scores": {"overall": 5}},
        ])
        pd.build_digest(self.root, "demo", brain_dir=str(self.brain), backfill=True)
        saved = json.loads(rpath.read_text(encoding="utf-8"))
        self.assertEqual(saved[0]["cid"], "fccc0000-0000-0000-0000-000000000000")

    def test_integrity_flags_foreign_cid(self) -> None:
        self._write_transcript("4aaa0000-0000-0000-0000-000000000000", "/other/repo/app.py")
        self._write_retros([
            {"milestone_index": 2, "cid": "4aaa0000-0000-0000-0000-000000000000",
             "steps": 10, "retries": 0, "token_efficiency_grade": "A", "tool_reliability_scores": {"overall": 5}},
        ])
        digest = pd.build_digest(self.root, "demo", brain_dir=str(self.brain), backfill=False)
        self.assertTrue(any("cross-repo session mismatch" in msg for msg in digest["integrity_issues"]))


if __name__ == "__main__":
    unittest.main()
