"""Unit tests for Frontier Architect plan_engine fixes (concurrency, tactical master gate, commit hint)."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from plan_cli_helpers import assess_plan_scope, print_master_gate, print_retrospective_summary, resolve_commit_hint
from plan_scaffold import _triage_candidates
from plan_state import load_json, save_json


class TestPlanEngineFixes(unittest.TestCase):
    """Verify concurrent save_json, tactical master gate, and commit hint edge cases."""

    def test_concurrent_save_json_no_tmp_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "state.json"

            def _write(idx: int) -> None:
                save_json(target, {"worker": idx, "ok": True})

            with ThreadPoolExecutor(max_workers=6) as pool:
                list(pool.map(_write, range(24)))

            data = load_json(target)
            self.assertIsInstance(data, dict)
            self.assertTrue(data.get("ok"))
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

    def test_tactical_master_gate_vs_full_gate(self):
        ps = {"slug": "demo_master_roadmap", "title": "Demo Master", "child_plans": {}}
        buf_small = io.StringIO()
        with redirect_stdout(buf_small):
            print_master_gate(ps, 1, declared_child=None, tasks=[{"text": "one"}, {"text": "two"}])
        self.assertIn("MASTER STEP PRE-PLAN GATE (Step 1)", buf_small.getvalue())
        self.assertIn("Tactical Master Step", buf_small.getvalue())

        buf_large = io.StringIO()
        with redirect_stdout(buf_large):
            print_master_gate(ps, 2, declared_child=None, tasks=[{"text": str(i)} for i in range(4)])
        self.assertIn("MASTER STEP PRE-PLAN GATE (Step 2)", buf_large.getvalue())
        self.assertNotIn("Tactical Master Step", buf_large.getvalue())

    def test_resolve_commit_hint_precommitted_vs_audit_only(self):
        ps = {"slug": "step_4", "milestones": [{"index": 2, "title": "Verification"}]}
        hint_committed, has_diff = resolve_commit_hint(ps, 2, [], True, "b76f7a5")
        self.assertEqual(hint_committed, "(Already committed as b76f7a5)")
        self.assertTrue(has_diff)

        hint_audit, has_diff_audit = resolve_commit_hint(ps, 2, [], True, None)
        self.assertIn("verification/audit only", hint_audit)
        self.assertFalse(has_diff_audit)

    def test_tactical_master_gate_allows_concrete_4_file_slice(self):
        ps = {"slug": "perf_master_roadmap", "title": "Perf Master", "child_plans": {}}
        tasks = [
            {"text": "**Files**:"},
            {"text": "`dashboard/services/async_inference_worker.py`: Add worker."},
            {"text": "`dashboard/services/stream_worker.py`: Wire async step."},
            {"text": "`dashboard/stream_manager.py`: Event wakeup."},
            {"text": "`tests/test_async_inference_worker.py`: Add unit tests."},
            {"text": "**Verification**:"},
            {"text": "`python -m unittest tests/test_async_inference_worker.py`"},
        ]
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_master_gate(ps, 2, declared_child=None, tasks=tasks)
        self.assertIn("Tactical Master Step", buf.getvalue())

    def test_retrospective_summary_includes_commit_reminder(self):
        entry = {
            "milestone_index": 1,
            "token_efficiency_grade": "A",
            "tool_reliability_scores": {"overall": 5},
            "went_well": ["Clean vertical slice"],
        }
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_retrospective_summary(entry, "demo_plan", ".frontier/plans/demo_plan/LEARNING_SCAFFOLD.md")
        self.assertIn("Commit Reminder", buf.getvalue())
        self.assertIn("Suggested Commit", buf.getvalue())

    def test_triage_candidates_dedupes_and_filters_codified(self):
        with tempfile.TemporaryDirectory() as tmp:
            agents_md = Path(tmp) / "AGENTS.md"
            agents_md.write_text(
                "Use `ProcessingModeService` and `should_hibernate_camera` for focus_only.\n",
                encoding="utf-8",
            )
            items = [
                "Update `ProcessingModeService` `should_hibernate_camera()` for focus_only.",
                "Always scale `warmup_timeout` proportionally with `read_timeout`.",
                "Always scale warmup_timeout proportionally with read_timeout!",
            ]
            triaged = _triage_candidates(items, [agents_md])
            self.assertEqual(triaged, ["Always scale `warmup_timeout` proportionally with `read_timeout`."])

    def test_verify_cmd_and_retrospective_summary_cli_aliases(self):
        import plan_engine

        parser = plan_engine.build_parser()
        v_args = parser.parse_args(["verify", "demo_plan", "--verify-cmd", "python -m unittest"])
        self.assertEqual(v_args.command, "python -m unittest")
        self.assertIsNone(v_args.timeout)
        r_args = parser.parse_args(["retrospective", "demo_plan", "--summary", "Clean milestone"])
        self.assertEqual(r_args.notes, "Clean milestone")
        self.assertIsNone(r_args.went_well)
        r_dec_args = parser.parse_args(["retrospective", "--plan", "demo_plan", "--decisions", "Kept helpers modular"])
        self.assertEqual(r_dec_args.slug, "demo_plan")
        self.assertEqual(r_dec_args.notes, "Kept helpers modular")
        a_args = parser.parse_args(["advance", "demo_plan", "--milestone", "2", "--note", "Milestone 2 summary"])
        self.assertEqual(a_args.note, "Milestone 2 summary")
        a_sum_args = parser.parse_args(["advance", "--plan", "demo_plan", "--milestone", "2", "--summary", "Via summary"])
        self.assertEqual(a_sum_args.slug, "demo_plan")
        self.assertEqual(a_sum_args.note, "Via summary")
        a_notes_args = parser.parse_args(["advance", "demo_plan", "--milestone", "2", "--notes", "Via notes"])
        self.assertEqual(a_notes_args.note, "Via notes")

    def test_advance_single_milestone_reminds_when_retrospective_missing(self):
        import plan_engine

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan_p = root / ".TODO" / "single_m_plan.md"
            plan_p.parent.mkdir(parents=True, exist_ok=True)
            plan_p.write_text("# Single\n\nTests: `pytest tests/`\n\n## Milestone 1: Do work\n- [ ] **a.py**: task\n", encoding="utf-8")
            parser = plan_engine.build_parser()
            self.assertEqual(plan_engine.cmd_init(root, parser.parse_args(["init", str(plan_p)])), 0)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = plan_engine.cmd_advance(root, parser.parse_args(["advance", "single_m_plan", "--milestone", "1"]))
            self.assertEqual(rc, 0)
            self.assertIn("Reminder: run `plan_engine.py retrospective single_m_plan --milestone 1", buf.getvalue())

    def test_retrospective_warns_when_tri_steps_or_retries_missing(self):
        import plan_engine
        import plan_telemetry

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan_p = root / ".TODO" / "retro_warn_plan.md"
            plan_p.parent.mkdir(parents=True, exist_ok=True)
            plan_p.write_text("# Warn\n\nTests: `pytest tests/`\n\n## Milestone 1: Do work\n- [x] **a.py**: task\n", encoding="utf-8")
            parser = plan_engine.build_parser()
            self.assertEqual(plan_engine.cmd_init(root, parser.parse_args(["init", str(plan_p)])), 0)
            buf = io.StringIO()
            with redirect_stdout(buf), patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "", "AGY_CONVERSATION_ID": ""}):
                rc = plan_telemetry.cmd_retrospective(
                    root,
                    parser.parse_args(["retrospective", "retro_warn_plan", "--milestone", "1", "--grade", "A"]),
                )
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("Warning: --tri omitted", out)
            self.assertIn("Warning: --steps/--retries unresolved", out)

    def test_resolve_cid_telemetry_preserves_explicit_counts_and_infers_retries(self):
        import argparse
        import plan_telemetry

        fake_row = {"cid": "full-cid-1234", "steps": 42, "total_failures": 7}
        with patch("plan_digest.audit_single_cid", return_value=fake_row), \
             patch("plan_sessions.current_session", return_value=("agy", "full-cid-1234")):
            # Explicit --cid with explicit --steps/--retries preserves both
            ns = argparse.Namespace(cid="full-cid", brain_dir=None)
            self.assertEqual(plan_telemetry._resolve_cid_telemetry(ns, 10, 2), (10, 2, "full-cid-1234"))
            # Explicit --steps alone infers missing --retries from running session
            ns2 = argparse.Namespace(cid=None, brain_dir=None)
            self.assertEqual(plan_telemetry._resolve_cid_telemetry(ns2, 10, None), (10, 7, "full-cid-1234"))

    def test_tactical_master_gate_counts_all_paths_per_line(self):
        ps = {"slug": "demo_master_roadmap", "title": "Demo Master", "child_plans": {}}
        tasks = [
            {"text": "`pkg/a.py`, `pkg/b.py`, `pkg/c.py`"},
            {"text": "`pkg/d.py`, `pkg/e.py`, `pkg/f.py`"},
        ]
        buf = io.StringIO()
        with redirect_stdout(buf):
            print_master_gate(ps, 2, declared_child=None, tasks=tasks)
        out = buf.getvalue()
        self.assertNotIn("Tactical Master Step", out)
        self.assertIn("MANDATORY: DO NOT implement this entire master step in one turn.", out)

    def test_assess_plan_scope_warns_on_overloaded_single_milestone_child(self):
        ps = {"slug": "step_2_demo", "title": "Step 2", "child_plans": {}, "parent_plan": {"slug": "demo_master", "milestone": 2}}
        one_m = {"milestones": [{"index": 1, "tasks": [{"text": f"**pkg/f{i}.py**: edit"} for i in range(7)]}]}
        warn = assess_plan_scope(one_m, ps, parent_arg="demo_master")
        self.assertIsNotNone(warn)
        self.assertIn("GRANULARITY WARNING (SINGLE-MILESTONE CHILD)", warn)

        two_m = {"milestones": [{"index": 1, "tasks": [{"text": "**pkg/f1.py**: a"}]}, {"index": 2, "tasks": [{"text": "**pkg/f2.py**: b"}]}]}
        self.assertIsNone(assess_plan_scope(two_m, ps, parent_arg="demo_master"))

        overloaded_two_m = {
            "milestones": [
                {"index": 1, "tasks": [{"text": f"**pkg/f{i}.py**: a"} for i in range(10)]},
                {"index": 2, "tasks": [{"text": "**pkg/f11.py**: b"}]},
            ]
        }
        overload_warn = assess_plan_scope(overloaded_two_m, ps, parent_arg="demo_master")
        self.assertIsNotNone(overload_warn)
        self.assertIn("GRANULARITY WARNING (MILESTONE OVERLOAD)", overload_warn)
        master_ps = {"slug": "demo_master_roadmap", "title": "Demo Master", "child_plans": {}}
        self.assertIsNone(assess_plan_scope(overloaded_two_m, master_ps, parent_arg=None))

    def test_h3_subheadings_inside_h2_milestone_parse_and_patch_without_checking_verifier_bullets(self):
        from plan_parser import parse_plan_markdown, patch_milestone_checkboxes

        md = (
            "# Step 4 Plan\n\n"
            "Tests: `pytest tests/`\n\n## Milestone 1: First\n\n"
            "### Goal\nDo first thing.\n\n"
            "### Tasks\n"
            "- [ ] **a.py**: task one\n"
            "- [ ] **b.py**: task two\n\n"
            "### Verifier\n"
            "- `diagnose.py tests tests/test_a.py`\n\n"
            "## Milestone 2: Second\n\n"
            "### Tasks\n"
            "- [ ] **c.py**: task three\n\n"
            "## Scenario Combinations Matrix\n"
            "| S | T | E |\n|---|---|---|\n| x | y | z |\n"
        )
        parsed = parse_plan_markdown(md)
        self.assertEqual([len(m["tasks"]) for m in parsed["milestones"]], [2, 1])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / ".TODO" / "h3_plan.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(md.encode("utf-8"))
            patched = patch_milestone_checkboxes(p, 1)
            self.assertEqual(patched, 2)
            out_md = p.read_text(encoding="utf-8")
            self.assertIn("- [x] **a.py**: task one", out_md)
            self.assertIn("- `diagnose.py tests tests/test_a.py`", out_md)
            self.assertNotIn("- [x] `diagnose.py tests", out_md)
            self.assertIn("- [ ] **c.py**: task three", out_md)

    def test_retrospective_accepts_lesson_alias_and_zero_task_warns(self):
        import plan_engine

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / ".TODO" / "empty_m.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes("# Empty M\n\nTests: `pytest tests/`\n\n## Milestone 1: Blank\n\nJust prose.\n".encode("utf-8"))
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(plan_engine.main(["init", str(p)], root=root), 0)
                self.assertEqual(plan_engine.main(["advance", "empty_m", "--milestone", "1"], root=root), 0)
                self.assertEqual(
                    plan_engine.main(["retrospective", "empty_m", "--milestone", "1", "--tri", "5", "--steps", "10", "--retries", "0", "--lesson", "Keep it clean"], root=root),
                    0,
                )
            out = buf.getvalue()
            self.assertIn("ZERO-TASK WARNING", out)
            self.assertIn("patched 0 checkboxes (0 parsed tasks)", out)
            self.assertIn("Keep it clean", out)

    def test_advance_warns_unverified_even_on_clean_tree_and_checks_all_prior_retros(self):
        import plan_engine

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / ".TODO" / "three_m.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(
                "# Three\n\nTests: `pytest tests/`\n\n## Milestone 1: A\n- [ ] **a.py**: a\n\n"
                "## Milestone 2: B\n- [ ] **b.py**: b\n\n"
                "## Milestone 3: C\n- [ ] **c.py**: c\n",
                encoding="utf-8",
            )
            self.assertEqual(plan_engine.main(["init", str(p)], root=root), 0)
            with patch.object(plan_engine, "_get_working_tree_code_changes", return_value=([], True)):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    self.assertEqual(plan_engine.main(["advance", "three_m", "--milestone", "1"], root=root), 0)
                self.assertIn("WARNING: no passing `verify` is recorded for Milestone 1", buf.getvalue())

                buf3 = io.StringIO()
                with redirect_stdout(buf3):
                    self.assertEqual(plan_engine.main(["advance", "three_m", "--milestone", "3"], root=root), 0)
                out3 = buf3.getvalue()
                self.assertIn("WARNING: no passing `verify` is recorded for Milestone 3", out3)
                self.assertIn("Milestone(s) 1, 2 have no retrospective logged yet", out3)

            buf_m2 = io.StringIO()
            with redirect_stdout(buf_m2):
                self.assertEqual(plan_engine.main(["retrospective", "three_m", "--milestone", "2", "--tri", "5,5,5,5", "--steps", "10", "--retries", "0"], root=root), 0)
            buf_m3_again = io.StringIO()
            with redirect_stdout(buf_m3_again):
                self.assertEqual(plan_engine.main(["advance", "three_m", "--milestone", "3"], root=root), 0)
            self.assertIn("Milestone 1 has no retrospective logged yet", buf_m3_again.getvalue())

    def test_py_sh_prefers_cwd_venv_over_system_python(self):
        py_sh = Path(__file__).resolve().parents[1] / "scripts" / "py.sh"
        text = py_sh.read_text(encoding="utf-8")
        self.assertIn('"$PWD/.venv/bin/python"', text)
        self.assertLess(text.index('"$PWD/.venv/bin/python"'), text.index('"$VIRTUAL_ENV/bin/python"'))

    def test_get_repo_root_resolves_single_skills_child_from_non_git_parent(self):
        from plan_state import get_repo_root
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp).resolve()
            (parent / ".TODO").mkdir()
            skills = parent / "skills"
            (skills / ".git").mkdir(parents=True)
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertEqual(get_repo_root(parent), skills)
            self.assertIn("not a git repo", err.getvalue())
            (parent / "other" / ".git").mkdir(parents=True)
            err2 = io.StringIO()
            with redirect_stderr(err2):
                self.assertEqual(get_repo_root(parent), skills)
            self.assertIn("not a git repo", err2.getvalue())

    def test_commit_suggestion_strips_changed_filenames(self):
        from plan_commit_hint import build_commit_suggestion
        cases = [
            (1, "SSOT retro_commit_check.py & transcript_checks.py Fixes", None, "SSOT Fixes"),
            (1, "Fix retro_commit_check.py parser", ["system-diagnostics/scripts/retro_commit_check.py"], "fix parser"),
            (2, "retro_commit_check.py", ["retro_commit_check.py"], "complete milestone 2"),
        ]
        for idx, title, files, want in cases:
            ps = {"slug": "demo_plan", "total_milestones": 2, "milestones": [{"index": idx, "title": title}]}
            self.assertEqual(
                build_commit_suggestion(ps, idx, changed_files=files),
                f'git commit -m "feat(demo): [M{idx}/2] {want}"',
            )

    def test_commit_suggestion_uses_removesuffix_for_mid_string_plan(self):
        from plan_commit_hint import build_commit_suggestion
        ps = {"slug": "my_plan_v2_plan", "total_milestones": 3, "milestones": [{"index": 1, "title": "Normalize slug"}]}
        self.assertEqual(build_commit_suggestion(ps, 1), 'git commit -m "feat(my-plan-v2): [M1/3] normalize slug"')


if __name__ == "__main__":
    unittest.main()
