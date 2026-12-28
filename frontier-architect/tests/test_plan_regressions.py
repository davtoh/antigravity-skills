#!/usr/bin/env python3
"""Targeted regression tests for recent frontier-architect script fixes."""

import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from plan_cli_helpers import _suggest_slice_tools
from plan_engine import main as engine_main
from plan_state import get_frontier_dir, load_json
from plan_telemetry import _upsert_retro


class TestFrontierRegressions(unittest.TestCase):
    """Verify PowerShell-safe slice tools and workspace-scoped retrospective upserts."""

    def test_slice_tools_never_emit_double_ampersand(self):
        """UI slice tool suggestions must not chain commands with PowerShell-incompatible &&."""
        tools = _suggest_slice_tools({"tasks": [{"text": "Update dashboard modal layout in app.js"}]})
        self.assertTrue(any("diagnose.py surface" in t for t in tools))
        self.assertTrue(any("diagnose.py ui" in t for t in tools))
        for cmd in tools:
            self.assertNotIn("&&", cmd)

    def test_upsert_retro_replaces_incomplete_entry_without_cid(self):
        """An incomplete entry without a CID is replaced when a complete entry arrives."""
        entries = [{"milestone_index": 1, "steps": None, "token_efficiency_grade": "A"}]
        _upsert_retro(entries, {"milestone_index": 1, "steps": 24, "retries": 0, "token_efficiency_grade": "A"})
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["steps"], 24)

    def test_workspace_retrospectives_isolate_plans_sharing_cid(self):
        """Two plans logging Milestone 1 under the same CID must not overwrite each other in state.json."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".TODO").mkdir()
            (root / ".TODO" / "alpha.md").write_text("# Alpha\nTests: `pytest tests/`\n\n## Milestone 1: A\n- [ ] **a.py**: task\n", encoding="utf-8")
            (root / ".TODO" / "beta.md").write_text("# Beta\nTests: `pytest tests/`\n\n## Milestone 1: B\n- [ ] **b.py**: task\n", encoding="utf-8")
            self.assertEqual(engine_main(["init", ".TODO/alpha.md"], root=root), 0)
            self.assertEqual(engine_main(["init", ".TODO/beta.md"], root=root), 0)
            cid = "11111111-2222-3333-4444-555555555555"
            self.assertEqual(engine_main(["retrospective", "alpha", "--milestone", "1", "--steps", "10", "--retries", "0", "--cid", cid], root=root), 0)
            self.assertEqual(engine_main(["retrospective", "beta", "--milestone", "1", "--steps", "15", "--retries", "0", "--cid", cid], root=root), 0)
            ws = load_json(get_frontier_dir(root) / "state.json", {})
            ws_retros = ws.get("retrospectives", [])
            self.assertEqual(len(ws_retros), 2)
            self.assertEqual({r.get("_slug") for r in ws_retros}, {"alpha", "beta"})

    def test_digest_dedupes_short_prefix_and_full_cid_across_entries_and_cli_args(self):
        """Passing a short CID prefix to digest must not duplicate a recorded full UUID."""
        import plan_digest as pd

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".TODO").mkdir()
            (root / ".TODO" / "demo.md").write_text("# Demo\nTests: `pytest tests/`\n\n## Milestone 1: A\n- [ ] **a.py**: task\n", encoding="utf-8")
            self.assertEqual(engine_main(["init", ".TODO/demo.md"], root=root), 0)
            full_cid = "9741e238-9bcb-4998-a0c7-f3914d12a749"
            retros_p = get_frontier_dir(root) / "plans" / "demo" / "retrospectives.json"
            retros_p.write_text(
                f'[{{"milestone_index": 1, "cid": "{full_cid}", "steps": 97, "retries": 3, "token_efficiency_grade": "B", "tool_reliability_scores": {{"overall": 5}}}}]',
                encoding="utf-8",
            )
            brain = root / "brain"
            log_dir = brain / full_cid / ".system_generated" / "logs"
            log_dir.mkdir(parents=True)
            (log_dir / "transcript.jsonl").write_text('{"type": "GENERIC", "content": "ok"}\n', encoding="utf-8")

            d_no_disk = pd.build_digest(root, "demo", cids=["9741e238", "9741E238"], brain_dir=str(root / "empty_brain"))
            self.assertEqual(d_no_disk["cids"], [full_cid])
            self.assertEqual([r["cid"] for r in d_no_disk["transcripts"]], [full_cid])

            d_disk = pd.build_digest(root, "demo", cids=["9741e238", "9741E238"], brain_dir=str(brain))
            self.assertEqual(d_disk["cids"], [full_cid])
            self.assertEqual([r["cid"] for r in d_disk["transcripts"]], [full_cid])

    def test_retrospective_emits_turn_end_echo_markdown_block(self):
        """plan_engine.py retrospective must emit a copy-pasteable Continuous Learning block."""
        import io
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".TODO").mkdir()
            (root / ".TODO" / "demo.md").write_text("# Demo\nTests: `pytest tests/`\n\n## Milestone 1: A\n- [ ] **a.py**: task\n", encoding="utf-8")
            self.assertEqual(engine_main(["init", ".TODO/demo.md"], root=root), 0)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = engine_main([
                    "retrospective", "demo", "--milestone", "1", "--steps", "20", "--retries", "0",
                    "--went-well", "Fast verification", "--learn", "Keep CSS classes isolated",
                    "--skill-learn", "Echo turn-end summary",
                ], root=root)
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("### Continuous Learning & Introspective Options", out)
            self.assertIn("- **What went well**: Fast verification", out)
            self.assertIn("- **`/learn` candidate (project)**: Keep CSS classes isolated", out)
            self.assertIn("- **`/learn` candidate (skill)**: Echo turn-end summary", out)
            self.assertIn("- **Introspective Options**: Review `.frontier/plans/demo/LEARNING_SCAFFOLD.md`", out)

    def test_enrich_entry_from_audit_uses_calls_and_path_keys(self) -> None:
        from unittest.mock import patch
        import plan_telemetry

        entry: dict = {}
        fake_row = {
            "parallel_same_file_edits": [
                {"step": 77, "path": "c:/repo/tests/foo.py", "calls": 3},
                {"step": 80, "path": "c:/repo/tests/foo.py", "calls": 2},
            ],
            "repeated_reads": {},
        }
        with patch("plan_digest.audit_single_cid", return_value=fake_row):
            plan_telemetry._enrich_entry_from_audit(entry, "12345678", None)
        self.assertEqual(entry["skill_learn_candidates"], ["Transcript audit: 2 parallel same-file edit(s) (foo.py)"])

    def test_cap_tri_by_grade_clamps_token_and_hypothesis_scores(self) -> None:
        import plan_telemetry

        tri = {"token_efficiency": 5, "hypothesis_accuracy": 5, "tool_reliability": 5, "architectural_defense": 5, "overall": 5}
        capped = plan_telemetry._cap_tri_by_grade(tri, "C")
        self.assertEqual(capped["token_efficiency"], 3)
        self.assertEqual(capped["hypothesis_accuracy"], 3)
        self.assertEqual(capped["overall"], 4)

    def test_format_digest_emits_health_alerts_when_flagged(self) -> None:
        import plan_digest

        digest = {
            "slug": "demo", "title": "Demo", "status": "completed", "retro_entries": 1,
            "milestones": [{"index": 1, "title": "M1", "status": "completed", "sha": "abc1234"}],
            "integrity_issues": [], "went_well": [], "learn_candidates": [], "skill_learn_candidates": [],
            "tool_gaps": [], "escalations": ["budget failed"], "cids": ["8bac2cdd"],
            "transcripts_unavailable": False, "next_step": "Done",
            "transcripts": [{"cid": "8bac2cdd", "steps": 138, "total_failures": 6, "suggested_grade_cap": "C",
                             "subagents": ["s1"], "parallel_same_file_edits": [{"step": 1}], "reads_while_pending": 4, "subagent_overlap_reads": 4}],
        }
        md = plan_digest.format_digest(digest)
        self.assertIn("## Health Alerts", md)
        self.assertIn("Grade cap C on 8bac2cdd", md)
        self.assertIn("1 parallel same-file edit(s)", md)
        self.assertIn("8 subagent dup reads", md)
        self.assertIn("Escalated: budget failed", md)

    @staticmethod
    def _cli_json(root: Path, argv: list[str]) -> dict:
        import io
        import json
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            assert engine_main(argv, root=root) == 0
        return json.loads(buf.getvalue())

    def test_zero_task_master_milestone_syncs_and_persists_completed_status(self) -> None:
        """0-task Master milestones transition to and stay completed when their child plan completes."""
        import io
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            todo = root / ".TODO"
            todo.mkdir()
            (todo / "master.md").write_text("# Zero Task Master\nTests: `pytest tests/`\n\n## Step 1: Core\n- **Child Plan**: `.TODO/child_one.md`\n\n## Step 2: Followup\n- [ ] Finish\n", encoding="utf-8")
            (todo / "child_one.md").write_text("# Child One\nTests: `pytest tests/`\n\n## Milestone 1: Work\n- [ ] Do work\n", encoding="utf-8")
            self.assertEqual(engine_main(["init", ".TODO/master.md"], root=root), 0)
            self.assertEqual(engine_main(["init", ".TODO/child_one.md", "--parent", "master", "--milestone", "1"], root=root), 0)
            buf_adv = io.StringIO()
            with redirect_stdout(buf_adv):
                self.assertEqual(engine_main(["advance", "child_one", "--milestone", "1", "--commit", "abc1234"], root=root), 0)
            self.assertIn("Master Sync (Auto): Marked parent 'master' Master Step 1 complete", buf_adv.getvalue())
            master_ps = self._cli_json(root, ["status", "master", "--json"])["plan"]
            self.assertEqual((master_ps["milestones"][0]["status"], master_ps["milestones"][0]["commit_sha"]), ("completed", "abc1234"))
            self.assertTrue(master_ps["milestones"][0].get("completed_at"))
            self.assertEqual((master_ps["active_milestone_index"], master_ps["status"]), (2, "in_progress"))
            self.assertEqual(engine_main(["advance", "master", "--milestone", "2", "--commit", "def5678"], root=root), 0)
            done_ps = self._cli_json(root, ["status", "master", "--json"])["plan"]
            self.assertEqual((done_ps["status"], [m["status"] for m in done_ps["milestones"]]), ("completed", ["completed", "completed"]))

    def test_zero_task_master_all_steps_completed_matches_plan_status_and_no_sync_parent(self) -> None:
        """0-task Master with --no-sync-parent still reports completed across status, plan-status, and digest."""
        import plan_digest
        from plan_engine_sync import _auto_sync_parent

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            todo = root / ".TODO"
            todo.mkdir()
            (todo / "master_zero.md").write_text("# All Zero Master\nTests: `pytest tests/`\n\n## Step 1: Only\n- **Child Plan**: `.TODO/child_only.md`\n", encoding="utf-8")
            (todo / "child_only.md").write_text("# Child Only\nTests: `pytest tests/`\n\n## Milestone 1: Work\n- [ ] Do work\n", encoding="utf-8")
            self.assertEqual(engine_main(["init", ".TODO/master_zero.md"], root=root), 0)
            self.assertEqual(engine_main(["init", ".TODO/child_only.md", "--parent", "master_zero", "--milestone", "1"], root=root), 0)
            self.assertEqual(engine_main(["advance", "child_only", "--milestone", "1", "--no-sync-parent"], root=root), 0)
            st_ps = self._cli_json(root, ["status", "master_zero", "--json"])["plan"]
            self.assertEqual((st_ps["status"], st_ps["milestones"][0]["status"]), ("completed", "completed"))
            self.assertEqual(self._cli_json(root, ["plan-status", "master_zero", "--json"])["plans"][0]["state"], "completed")
            ws_digest = plan_digest.build_workspace_digest(root, brain_dir=str(root / "empty_brain"))
            self.assertEqual(next(p for p in ws_digest["plans"] if p["slug"] == "master_zero")["status"], "completed")
            child_ps = load_json(get_frontier_dir(root) / "plans" / "child_only" / "state.json", {})
            self.assertIsNone(_auto_sync_parent(root, child_ps, "9999999", "2026-12-28T00:00:00Z", False))

    def test_milestone_with_unchecked_tasks_not_overridden_by_completed_child(self) -> None:
        """Milestones that explicitly declare unchecked tasks stay governed by their checkboxes."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            todo = root / ".TODO"
            todo.mkdir()
            (todo / "master_tasks.md").write_text("# Tasked Master\nTests: `pytest tests/`\n\n## Step 1: Work\n- [ ] Explicit task\n- **Child Plan**: `.TODO/child_t.md`\n", encoding="utf-8")
            (todo / "child_t.md").write_text("# Child T\nTests: `pytest tests/`\n\n## Milestone 1: Work\n- [ ] Do work\n", encoding="utf-8")
            self.assertEqual(engine_main(["init", ".TODO/master_tasks.md"], root=root), 0)
            self.assertEqual(engine_main(["init", ".TODO/child_t.md", "--parent", "master_tasks", "--milestone", "1"], root=root), 0)
            self.assertEqual(engine_main(["advance", "child_t", "--milestone", "1", "--no-sync-parent"], root=root), 0)
            st_ps = self._cli_json(root, ["status", "master_tasks", "--json"])["plan"]
            self.assertEqual((st_ps["status"], st_ps["milestones"][0]["status"]), ("in_progress", "active"))


if __name__ == "__main__":
    unittest.main()
