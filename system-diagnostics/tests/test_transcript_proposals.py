"""Tests for transcript_proposals: Antigravity/Claude extraction, cross-checking, and rendering."""

import argparse
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import transcript_auditor as ta  # noqa: E402
import transcript_claude_render as render  # noqa: E402
import transcript_list as tl  # noqa: E402
import transcript_proposals as tp  # noqa: E402
import transcript_router as router  # noqa: E402


def _write_ag(brain: Path, cid: str, steps: list[dict]) -> None:
    log = brain / cid / ".system_generated" / "logs"
    log.mkdir(parents=True, exist_ok=True)
    (log / "transcript.jsonl").write_text("\n".join(json.dumps(s) for s in steps) + "\n", encoding="utf-8")


def _write_claude(claude_dir: Path, slug: str, sid: str, records: list[dict]) -> None:
    proj = claude_dir / slug
    proj.mkdir(parents=True, exist_ok=True)
    (proj / f"{sid}.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")


class TestRetroNotes(unittest.TestCase):
    def test_went_well_and_went_wrong_notes_are_not_proposals(self) -> None:
        notes = "\n".join(f"- **{label}** the new check found a real failure on its first run" for label in (
            "What went well:", "Went well:", "Went wrong:", "What went wrong, and a better approach:", "went well -"))
        body = f"### Continuous Learning & Introspective Options\n{notes}\n- **Tool gap:** `run_checks.py` hides the exit code of a failed step\n"
        self.assertEqual([p["kind"] for p in tp.extract_proposals_from_text(body)], ["flag"])

    def test_better_approach_and_options_lines_are_not_proposals(self) -> None:
        notes = ("- **Better approach**: run every test file that imports the changed helper first", "- **A better approach:** run the size test after a doc edit",
                 "- **Options**: `/learn`, or review the scaffold of this plan", "- Options: /learn to keep the two lessons above")
        kept = "- Options dialog in `settings_page.py` loses the chosen value on reload"
        body = "### Continuous Learning & Introspective Options\n" + "\n".join((*notes, kept))
        self.assertEqual([p["text"] for p in tp.extract_proposals_from_text(body)], [kept[2:]])

    def test_a_registered_backlog_is_a_status_and_not_a_proposal(self) -> None:
        kept = "**Backlog:** check that the plan is registered before `advance` runs"
        body = f"- **Backlog:** `demo_tooling_backlog` is registered with three milestones. None of it is built yet.\n- {kept}"
        self.assertEqual([p["text"] for p in tp.extract_proposals_from_text(body)], [kept])

    def test_filters_next_milestone_and_transcript_audit_echoes(self) -> None:
        text = (
            "### Continuous Learning & Introspective Options\n"
            "- **Next Milestone**: Run `/frontier-architect continue demo_plan` for Milestone 5\n"
            "- **Next Milestones**: Finish remaining backlog tasks after review\n"
            "- **Transcript audit**: ab12cd34 had 2 read_fail path-guess errors (use git grep first)\n"
            "- **Tool gap**: Transcript audit: ef56ab78 repeated reads detected on `helper.py`\n"
            "- **Suggestion**: Add retry backoff helper for `transcript_fetch.py` network errors\n"
            "**Next Milestone**\n"
            "- Continue Milestone 5 and update docs after tests pass\n"
        )
        extracted = tp.extract_proposals_from_text(text, step_idx=11)
        self.assertEqual([p["kind"] for p in extracted], ["suggestion"])
        self.assertIn("transcript_fetch.py", extracted[0]["text"])

    def test_keeps_real_proposal_mentioning_transcript_audit(self) -> None:
        text = "- **Suggestion**: Fix transcript audit parser for truncated output lines\n"
        extracted = tp.extract_proposals_from_text(text, step_idx=3)
        self.assertEqual(len(extracted), 1)
        self.assertIn("transcript audit parser", extracted[0]["text"])

    def test_filters_markdown_prefixed_self_echoes_and_retro_meta_lines(self) -> None:
        text = (
            "### Continuous Learning & Introspective Options\n"
            "- **Transcript audit:** ab12cd34 had 3 repeated reads\n"
            "- **Summary**: **Transcript audit:** cd56ef78 flagged 2 failures\n"
            "- **Tool gap:** *Transcript audit:* ef90ab12 missed commit hint\n"
            "- __Audit__: __Transcript audit:__ 1234abcd had overlap reads\n"
            "- **Retrospective:** Milestone 3 complete, grade A, TRI 5/5/5/5\n"
            "- **Root Cause Logged:** Fixed regex exemption in `transcript_checks.py`\n"
            "- **Tool gap logged:** Recorded overlap filename gap in ledger\n"
            "- **Suggestion**: Add CLI flag for exporting retrospective summaries\n"
        )
        extracted = tp.extract_proposals_from_text(text, step_idx=12)
        self.assertEqual(len(extracted), 1)
        self.assertEqual(extracted[0]["kind"], "suggestion")
        self.assertIn("exporting retrospective summaries", extracted[0]["text"])


class TestTranscriptProposals(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        self.brain = self.base / "brain"
        self.claude = self.base / "claude"
        self.root = self.base / "repo"
        (self.root / ".TODO" / "archive").mkdir(parents=True)
        (self.root / ".frontier").mkdir(parents=True)
        (self.root / ".TODO" / "active_plan.md").write_text(
            "# Active Plan\n\n- [ ] Add retry backoff helper in `retry_util.py` for flaky HTTP calls\n",
            encoding="utf-8",
        )
        (self.root / ".TODO" / "archive" / "done_plan.md").write_text(
            "# Done Plan\n\n- [x] Migrate `legacy_loader.py` to streaming JSON parser\n",
            encoding="utf-8",
        )
        (self.root / ".frontier" / "LEARN_QUEUE.md").write_text(
            "# Queue\n\n## Tooling & Script Gaps\n- Add timeout hint flag to `runner_cli.py` summary output\n",
            encoding="utf-8",
        )

    def test_extracts_introspective_and_explicit_items_and_skips_fences_and_boilerplate(self) -> None:
        text = (
            "Summary complete.\n"
            "```markdown\n"
            "- Proposal: Ignore items inside fenced code blocks\n"
            "```\n"
            "- **Follow-up**: Split `cache_store.py` lookup cache into TTL buckets\n"
            "- **Flag**: Missing exit code check in `sync_worker.py` cleanup handler\n"
            "\n"
            "### Continuous Learning & Introspective Options\n"
            "- **Skill candidate**: Add retry backoff helper in `retry_util.py` for flaky HTTP calls\n"
            "- **Suggestion**: Add timeout hint flag to `runner_cli.py` summary output\n"
            "- **Commit Reminder (MANDATORY if files changed)**: Paste the `Suggested Commit` block\n"
            "- **Introspective Options**: Review `.frontier/plans/demo/LEARNING_SCAFFOLD.md`\n"
            "\n"
            "### Next Heading\n"
            "- Regular bullet after introspective section should not be captured.\n"
        )
        extracted = tp.extract_proposals_from_text(text, step_idx=7)
        texts = [p["text"] for p in extracted]
        self.assertEqual(len(texts), 4)
        self.assertFalse(any("fenced code blocks" in t for t in texts))
        self.assertFalse(any("Commit Reminder" in t for t in texts))
        self.assertFalse(any("Regular bullet" in t for t in texts))
        self.assertEqual([p["kind"] for p in extracted], ["followup", "flag", "introspective", "suggestion"])
        self.assertTrue(all(p["step"] == 7 for p in extracted))

    def test_cross_checks_plan_archive_and_queue_statuses(self) -> None:
        items = [
            {"text": "Add retry backoff helper in `retry_util.py` for flaky HTTP calls", "kind": "introspective", "step": 1},
            {"text": "Migrate `legacy_loader.py` to streaming JSON parser", "kind": "proposal", "step": 2},
            {"text": "Add timeout hint flag to `runner_cli.py` summary output", "kind": "suggestion", "step": 3},
            {"text": "Add dry-run summary flag to `archive_tool.py` CLI", "kind": "followup", "step": 4},
        ]
        tagged = tp.tag_proposals(items, self.root)
        self.assertEqual([p["status"] for p in tagged], ["in_plan", "in_plan", "in_queue", "unadopted"])

    def test_dedupes_near_identical_proposals(self) -> None:
        items = [
            {"text": "Proposal: Extract validation helpers from `parser_core.py` module", "kind": "proposal", "step": 1},
            {"text": "Proposal: Extract validation helpers from `parser_core.py` module.", "kind": "proposal", "step": 3},
            {"text": "Extract validation helpers from `parser_core.py`", "kind": "suggestion", "step": 5},
        ]
        deduped = tp.dedupe_proposals(items)
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0]["step"], 1)

    def test_antigravity_and_claude_audit_and_markdown_rendering(self) -> None:
        ag_msg = (
            "### Continuous Learning & Introspective Options\n"
            "- **Suggestion**: Add dry-run summary flag to `archive_tool.py` CLI\n"
            "- **Proposal**: Add retry backoff helper in `retry_util.py` for flaky HTTP calls\n"
        )
        _write_ag(self.brain, "ag-sess-0001", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nCheck repo\n</USER_REQUEST>"},
            {"type": "PLANNER_RESPONSE", "content": ag_msg},
        ])
        cl_msg = "Done.\n- **Follow-up**: Expose structured JSON errors in `export_job.py` CLI\n"
        _write_claude(self.claude, "proj-a", "cl-sess-0002", [
            {"type": "user", "timestamp": "2026-12-20T10:00:00Z", "message": {"role": "user", "content": "Run check"}},
            {"type": "assistant", "timestamp": "2026-12-20T10:01:00Z", "message": {"role": "assistant", "content": [{"type": "text", "text": cl_msg}]}},
        ])

        ag_row = ta.audit_conversation(self.brain, "ag-sess-0001", root=self.root)
        self.assertEqual([p["status"] for p in ag_row["proposals"]], ["unadopted", "in_plan"])
        ag_md = ta.format_markdown([ag_row])
        self.assertIn("- PROPOSALS ag-sess-: 1 unadopted (2 total)", ag_md)
        self.assertIn("archive_tool.py", ag_md)
        self.assertNotIn("retry_util.py", ag_md)

        cl_row = router.audit("cl-sess-0002", vendor="claude", brain_dir=self.brain, claude_dir=self.claude, workspace=self.root)
        self.assertEqual(len(cl_row["proposals"]), 1)
        self.assertEqual(cl_row["proposals"][0]["status"], "unadopted")
        cl_md = render.format_rows([cl_row])
        self.assertIn("- PROPOSALS cl-sess-: 1 unadopted (1 total)", cl_md)
        self.assertIn("export_job.py", cl_md)

    def test_markdown_quiet_when_all_proposals_adopted(self) -> None:
        ag_msg = "- **Proposal**: Add retry backoff helper in `retry_util.py` for flaky HTTP calls\n"
        _write_ag(self.brain, "ag-clean-003", [{"type": "PLANNER_RESPONSE", "content": ag_msg}])
        row = ta.audit_conversation(self.brain, "ag-clean-003", root=self.root)
        self.assertEqual(row["proposals"][0]["status"], "in_plan")
        self.assertNotIn("PROPOSALS", ta.format_markdown([row]))

    def test_transcript_list_cli_attaches_proposals_in_json_and_markdown(self) -> None:
        _write_ag(self.brain, "ag-cli-00004", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nDo work\n</USER_REQUEST>"},
            {"type": "PLANNER_RESPONSE", "content": "- **Follow-up**: Add stale lock cleanup warning to `lock_mgr.py`\n"},
        ])
        ns_json = argparse.Namespace(
            cids=["ag-cli-00004"], latest=None, min_steps=1, workspace=str(self.root),
            brain_dir=str(self.brain), claude_dir=str(self.claude), project_dir=None,
            vendor="gemini", json=True, list=False, plan=None, export_summary=False,
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = tl.run_cli(ns_json, self.brain, root=self.root)
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload[0]["proposals"][0]["status"], "unadopted")
        self.assertIn("lock_mgr.py", payload[0]["proposals"][0]["text"])

        ns_md = argparse.Namespace(**{**vars(ns_json), "json": False})
        buf_md = io.StringIO()
        with redirect_stdout(buf_md):
            rc_md = tl.run_cli(ns_md, self.brain, root=self.root)
        self.assertEqual(rc_md, 0)
        self.assertIn("PROPOSALS ag-cli-0: 1 unadopted (1 total)", buf_md.getvalue())

    def test_filters_reflection_and_grade_summary_bullets_but_keeps_real_proposals(self) -> None:
        text = (
            "### Continuous Learning & Introspective Options\n"
            "- **What went well**: Clean vertical slice with zero regressions\n"
            "- **What went wrong**: Needed one extra pass on edge case\n"
            "- **Token Grade**: B (cap from step count)\n"
            "- **Token Efficiency Grade**: A (within budget)\n"
            "- **TRI**: tool_reliability=5, hypothesis_accuracy=4\n"
            "- **Suggestion**: Add retry trigger for flaky webhook delivery\n"
            "- **Tooling gap**: Expose JSON summary flag in `check_cli.py`\n"
        )
        extracted = tp.extract_proposals_from_text(text, step_idx=4)
        self.assertEqual([p["kind"] for p in extracted], ["suggestion", "flag"])
        self.assertIn("retry trigger", extracted[0]["text"])
        self.assertIn("check_cli.py", extracted[1]["text"])

    def test_filters_retrospective_logged_and_next_step_bullets(self) -> None:
        text = (
            "### Continuous Learning & Introspective Options\n"
            "- **Retrospective logged**: Saved entry for milestone 1 in ledger\n"
            "- **Next Step**: Run `/frontier-architect continue demo_plan` in a new session\n"
            "- **Next Steps**: Open a PR after running the full suite\n"
            "- **Suggested next step**: Add schema check for `config_loader.py`\n"
            "- **Suggestion**: Cache parsed manifests inside `manifest_store.py`\n"
        )
        extracted = tp.extract_proposals_from_text(text, step_idx=9)
        self.assertEqual([p["kind"] for p in extracted], ["suggestion", "suggestion"])
        self.assertIn("config_loader.py", extracted[0]["text"])
        self.assertIn("manifest_store.py", extracted[1]["text"])


class TestQueueOnlyDedup(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name).resolve()
        self.brain = self.base / "brain"
        self.claude = self.base / "claude"

    def test_attach_marks_longer_learn_queue_paraphrase_in_queue_without_todo(self) -> None:
        queue_only = self.base / "queue_only"
        (queue_only / ".frontier").mkdir(parents=True)
        (queue_only / ".frontier" / "LEARN_QUEUE.md").write_text(
            "# Workspace Learning Queue\n\n"
            "## Tooling & Script Gaps\n"
            "- Add timeout hint flag to `runner_cli.py` summary output\n",
            encoding="utf-8",
        )
        ag_msg = (
            "### Continuous Learning & Introspective Options\n"
            "- **Suggestion**: Remember to add timeout hint flag to `runner_cli.py` summary output "
            "so slow or stuck background runs are easier to diagnose later\n"
            "- **Follow-up**: Add dry-run summary flag to `archive_tool.py` CLI\n"
        )
        _write_ag(self.brain, "ag-queue-005", [{"type": "PLANNER_RESPONSE", "content": ag_msg}])
        row = {"cid": "ag-queue-005", "steps": 1, "total_failures": 0, "subagents": [], "reads_after_subagent": 0, "suggested_grade_cap": "A"}
        tp.attach([row], queue_only, self.brain, self.claude)
        self.assertEqual([p["status"] for p in row["proposals"]], ["in_queue", "unadopted"])
        notes: list[str] = []
        tp.append_proposal_notes(row, "ag-queue", notes)
        rendered = "\n".join(notes)
        self.assertIn("1 unadopted (2 total)", rendered)
        self.assertIn("archive_tool.py", rendered)
        self.assertNotIn("runner_cli.py", rendered)

    def test_run_cli_preserves_queue_only_root_for_proposal_dedup(self) -> None:
        queue_only = self.base / "cli_queue_only"
        (queue_only / ".frontier").mkdir(parents=True)
        (queue_only / ".frontier" / "LEARN_QUEUE.md").write_text(
            "## Skill & Tooling /learn Candidates\n"
            "- Add timeout hint flag to `runner_cli.py` summary output\n",
            encoding="utf-8",
        )
        _write_ag(self.brain, "ag-qcli-0006", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nDo work\n</USER_REQUEST>"},
            {"type": "PLANNER_RESPONSE", "content": "- **Suggestion**: Add timeout hint flag to `runner_cli.py` summary output\n"},
        ])
        ns = argparse.Namespace(
            cids=["ag-qcli-0006"], latest=None, min_steps=1, workspace=str(queue_only),
            brain_dir=str(self.brain), claude_dir=str(self.claude), project_dir=None,
            vendor="gemini", json=True, list=False, plan=None, export_summary=False,
        )
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = tl.run_cli(ns, self.brain, root=queue_only)
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload[0]["proposals"][0]["status"], "in_queue")


if __name__ == "__main__":
    unittest.main()
