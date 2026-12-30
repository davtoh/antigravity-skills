"""One fixture per Claude derivation row (Milestone 2), built from synthetic sessions only."""

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent / "scripts", HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import transcript_claude_render as render  # noqa: E402
import transcript_router as tr  # noqa: E402
from _claude_fixtures import rec, result, session, text, use  # noqa: E402

GEMINI_KEYS = (
    "cid steps planner_turns models observed_models tool_calls failures total_failures audit_catches tooling_cli_fails "
    "failure_samples user_corrections workflow_redirects subagents reads_after_subagent reads_while_pending "
    "subagent_overlap_reads repeated_reads parallel_same_file_edits plan_mode_calls schedule_while_subagent has_debug_retro "
    "has_commit_hint has_commit_hint_id has_learning_block cdp_live_fallbacks cdp_live_failures changelog_adds suggested_grade_cap"
).split()


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.claude, self.brain = self.root / "projects", self.root / "brain"
        self.brain.mkdir()

    def row(self, records: list, subagents: dict | None = None) -> dict:
        session(self.claude, "aaaa1111-0", records, subagents=subagents)
        return tr.audit("aaaa1111", "claude", self.brain, self.claude, workspace=self.root)


def bash(tid: str, cmd: str) -> dict:
    return use(tid, "Bash", command=cmd)


class TestFailures(_Base):
    def test_is_error_results_are_counted_by_tool_class(self) -> None:
        row = self.row([
            rec("user", text("go")),
            rec("assistant", bash("1", "false"), use("2", "Edit", file_path="/p/x.py"), use("3", "Read", file_path="/p/y.py"), use("4", "Grep", pattern="q")),
            rec("user", result("1", "Exit code 2\nboom", True), result("2", "no match", True), result("3", "missing", True), result("4", "bad", True)),
        ])
        self.assertEqual(row["failures"], {"cmd_fail": 1, "edit_fail": 1, "read_fail": 1, "tool_fail": 1})
        self.assertEqual(row["total_failures"], 4)
        self.assertEqual(len(row["failure_samples"]), 4)
        self.assertEqual(row["failure_samples"][0], "step 5 cmd_fail (false): boom")

    def test_nonzero_exit_without_is_error_counts_and_git_grep_miss_does_not(self) -> None:
        row = self.row([
            rec("assistant", bash("1", "make"), bash("2", "git grep nothing")),
            rec("user", result("1", "Exit code 2\nboom"), result("2", "Exit code 1")),
        ])
        self.assertEqual(row["failures"], {"cmd_fail": 1})

    def test_cli_usage_error_is_a_tooling_fail(self) -> None:
        row = self.row([
            rec("assistant", bash("1", "tool --x")),
            rec("user", result("1", "Exit code 2\nerror: unrecognized arguments: --x", True)),
        ])
        self.assertEqual((row["tooling_cli_fails"], row["total_failures"]), (1, 1))

    def test_test_runner_failure_is_an_audit_catch_not_a_failure(self) -> None:
        row = self.row([
            rec("assistant", bash("1", "python -m unittest discover -s tests")),
            rec("user", result("1", "Exit code 1\nFAILED (failures=2)", True)),
        ])
        self.assertEqual((row["audit_catches"], row["total_failures"]), (1, 0))

    def test_user_rejected_tool_call_is_not_a_failure(self) -> None:
        msg = "The user doesn't want to proceed with this tool use. The tool use was rejected"
        row = self.row([
            rec("assistant", bash("1", "git log | head")),
            rec("user", result("1", msg, True)),
        ])
        self.assertEqual((row["user_rejected"], row["total_failures"], row["failure_samples"]), (1, 0, []))

    def test_multiline_user_rejection_with_reason_still_excluded(self) -> None:
        msg = (
            "The user doesn't want to proceed with this tool use. The tool use was rejected.\n"
            "The user provided the following reason for the rejection:\n"
            "check git status before running git log"
        )
        row = self.row([
            rec("assistant", bash("1", "git log --stat -2 | head")),
            rec("user", result("1", msg, True)),
        ])
        self.assertEqual((row["user_rejected"], row["total_failures"], row["failure_samples"]), (1, 0, []))

    def test_subagent_failures_are_not_attributed_to_the_main_thread(self) -> None:
        row = self.row([rec("assistant", text("hi"))], subagents={"s1": [
            rec("assistant", bash("9", "false")), rec("user", result("9", "Exit code 1\nx", True))]})
        self.assertEqual(row["total_failures"], 0)


class TestSubagentMetrics(_Base):
    def test_read_issued_while_agent_call_pending(self) -> None:
        row = self.row([
            rec("assistant", use("1", "Agent", prompt="x"), use("2", "Read", file_path="/p/a.py")),
            rec("user", result("2", "ok"), result("1", "done")),
            rec("assistant", use("3", "Read", file_path="/p/b.py")),
        ])
        self.assertEqual((row["reads_while_pending"], row["subagent_overlap_reads"], row["reads_after_subagent"]), (1, 0, 1))

    def test_background_agent_stays_pending_until_task_notification(self) -> None:
        row = self.row([
            rec("assistant", use("1", "Agent", prompt="x", run_in_background="true")),
            rec("user", result("1", "Async agent launched; running in the background")),
            rec("assistant", bash("2", "cat /p/a.py"), use("3", "ScheduleWakeup", delaySeconds="60")),
            rec("user", text("<task-notification>done</task-notification>")),
            rec("assistant", use("4", "Read", file_path="/p/b.py")),
        ])
        self.assertEqual((row["reads_while_pending"], row["schedule_while_subagent"]), (1, 1))

    def test_main_read_of_file_a_subagent_already_read_is_overlap(self) -> None:
        row = self.row([
            rec("assistant", use("1", "Agent", prompt="x")),
            rec("user", result("1", "done")),
            rec("assistant", use("2", "Read", file_path="/p/src/a.py"), use("3", "Read", file_path="/p/src/other.py"),
                use("4", "Edit", file_path="/p/src/z.py")),  # a code edit: doc-only sessions suppress overlap (parity)
        ], subagents={"s1": [rec("assistant", use("9", "Read", file_path="/p/src/a.py"))]})
        self.assertEqual((row["subagent_overlap_reads"], row["reads_after_subagent"], row["reads_while_pending"]), (1, 1, 0))

    def test_doc_only_sessions_suppress_small_overlap_like_antigravity(self) -> None:
        row = self.row([
            rec("assistant", use("1", "Agent", prompt="x")),
            rec("user", result("1", "done")),
            rec("assistant", use("2", "Read", file_path="/p/src/a.py"), use("3", "Edit", file_path="/p/docs/n.md")),
        ], subagents={"s1": [rec("assistant", use("9", "Read", file_path="/p/src/a.py"))]})
        self.assertEqual(row["subagent_overlap_reads"], 0)

    def test_overlap_ignored_when_main_edits_that_file(self) -> None:
        row = self.row([
            rec("assistant", use("1", "Agent", prompt="x")),
            rec("user", result("1", "done")),
            rec("assistant", use("2", "Read", file_path="/p/src/a.py"), use("3", "Edit", file_path="/p/src/a.py")),
        ], subagents={"s1": [rec("assistant", use("9", "Read", file_path="/p/src/a.py"))]})
        self.assertEqual(row["subagent_overlap_reads"], 0)

    def test_schedule_without_pending_agent_is_not_flagged(self) -> None:
        row = self.row([rec("assistant", use("1", "ScheduleWakeup", delaySeconds="60"))])
        self.assertEqual(row["schedule_while_subagent"], 0)

    def test_foreground_agent_mentioning_background_not_flagged_as_bg_launch(self) -> None:
        row = self.row([
            rec("assistant", use("1", "Agent", prompt="inspect worker")),
            rec("user", result("1", "Inspected the background worker and found no issues.")),
            rec("assistant", use("2", "Read", file_path="/p/a.py"), use("3", "ScheduleWakeup", delaySeconds="60")),
        ])
        self.assertEqual((row["reads_while_pending"], row["schedule_while_subagent"]), (0, 0))

        bg_row = self.row([
            rec("assistant", use("1", "Agent", prompt="x", run_in_background=True)),
            rec("user", result("1", "Started agent.")),
            rec("assistant", use("2", "ScheduleWakeup", delaySeconds="60")),
        ])
        self.assertEqual(bg_row["schedule_while_subagent"], 1)


class TestPlanModeAndMarkers(_Base):
    def test_plan_mode_allowance_one_enter_two_exits(self) -> None:
        calls = [use(str(i), n) for i, n in enumerate(["EnterPlanMode", "ExitPlanMode", "EnterPlanMode", "ExitPlanMode", "ExitPlanMode"])]
        self.assertEqual(self.row([rec("assistant", *calls)])["plan_mode_calls"], 1 + 1)

    def test_text_and_command_markers(self) -> None:
        row = self.row([
            rec("user", text("<command-name>/app-debugger</command-name>")),
            rec("assistant", text("Suggested: git commit -m x"), text("### Continuous Learning & Introspective Options")),
        ])
        self.assertEqual((row["has_debug_retro"], row["has_commit_hint"], row["has_learning_block"]), (False, True, True))
        self.assertTrue(row["is_debug_session"])
        mention = self.row([rec("user", text("please run /app-debugger now, or paste: see /app-debugger docs"))])
        self.assertNotIn("is_debug_session", mention)
        self.assertTrue(self.row([rec("user", text("/app-debugger the login bug"))])["is_debug_session"])
        self.assertEqual(self.row([rec("assistant", text("hello"))])["has_debug_retro"], False)

    def test_debug_retro_counts_only_when_the_command_ran(self) -> None:
        cmd = "python diagnose.py debug-retro --cid x"
        ran = self.row([rec("assistant", bash("1", cmd)), rec("user", result("1", "ok"))])
        self.assertTrue(ran["has_debug_retro"])
        failed = self.row([rec("assistant", bash("1", cmd)), rec("user", result("1", "Exit code 2\nboom", error=True))])
        self.assertFalse(failed["has_debug_retro"])
        rejected = self.row([rec("assistant", bash("1", cmd))])
        self.assertFalse(rejected["has_debug_retro"])
        quoted = self.row([rec("assistant", bash("1", "cat notes /app-debugger")), rec("user", result("1", "ok"))])
        self.assertFalse(quoted["has_debug_retro"])

    def test_suggested_commit_wording_counts_as_commit_hint(self) -> None:
        row = self.row([rec("assistant", text("Suggested Commit: feat(x): [Plan - M1] do it"))])
        self.assertTrue(row["has_commit_hint"])
        self.assertFalse(row["has_commit_hint_id"])
        with_id = self.row([rec("assistant", text("Suggested Commit: feat(x): y\ncommit-hint --commit deadbeef"))])
        self.assertTrue(with_id["has_commit_hint_id"])
        self.assertFalse(self.row([rec("user", text("Suggested Commit please"))])["has_commit_hint"])

    def test_tool_printed_commit_hint_is_credited_but_not_echoed(self) -> None:
        row = self.row([
            rec("assistant", bash("1", "sh py.sh plan_engine.py advance plan")),
            rec("user", result("1", "Commit: N/A\n  Suggested Commit: feat(x): [P - M1] do it")),
        ])
        self.assertTrue(row["has_commit_hint"])
        self.assertFalse(row["commit_hint_echoed"])
        quoted = self.row([rec("assistant", use("1", "Read", file_path="/p/a.md")), rec("user", result("1", "Suggested Commit: x"))])
        self.assertFalse(quoted["has_commit_hint"])
        echoed = self.row([rec("assistant", text("Suggested Commit: feat(x): y"))])
        self.assertTrue(echoed["commit_hint_echoed"])

    def test_changelog_add_counts_successes_and_skips_help(self) -> None:
        row = self.row([
            rec("assistant", bash("1", "diagnose.py changelog add --x"), bash("2", "diagnose.py changelog add --help"), bash("3", "diagnose.py changelog add --y")),
            rec("user", result("1", "[changelog add] Added entry"), result("2", "usage"), result("3", "Exit code 1\nfail", True)),
        ])
        self.assertEqual(row["changelog_adds"], 1)

    def test_cdp_fallback_and_live_failure(self) -> None:
        row = self.row([
            rec("assistant", bash("1", "diagnose.py ui --live --allow-headless-fallback"), bash("2", "diagnose.py ui --live"), bash("3", "git diff")),
            rec("user", result("1", "[CDP] Live connection failed\n[CDP] Falling back to isolated headless browser"),
                result("2", "[CDP] Live connection failed"), result("3", "[CDP] Falling back to isolated headless browser")),
        ])
        self.assertEqual((row["cdp_live_fallbacks"], row["cdp_live_failures"]), (1, 1))

    def test_piped_head_tail_failures_are_reported_as_masked(self) -> None:
        row = self.row([
            rec("assistant", bash("1", "python3 -m unittest | tail -5"), bash("2", "ls | head -3")),
            rec("user", result("1", "Traceback (most recent call last):\nFAILED (failures=1)"), result("2", "a\nb")),
        ])
        self.assertEqual(row["masked_failures"], 1)

    def test_quoted_cdp_strings_from_read_or_heredoc_are_not_counted(self) -> None:
        quoted = "[CDP] Live connection failed\n[CDP] Falling back to isolated headless browser"
        row = self.row([
            rec("assistant", use("1", "Read", file_path="/x/cdp_inspect.py"), bash("2", "python3 - <<'EOF'\nopen('diagnose.py')\nEOF")),
            rec("user", result("1", quoted), result("2", quoted)),
        ])
        self.assertEqual((row["cdp_live_fallbacks"], row["cdp_live_failures"]), (0, 0))


class TestCuesAndShape(_Base):
    def test_english_and_spanish_corrections_and_redirects(self) -> None:
        prompts = ("build it", "no, wrong approach", "en vez de eso, hazlo simple", "switch to the opus model", "cambia a otro modelo")
        row = self.row([rec("user", text(p)) for p in prompts])
        self.assertEqual((len(row["user_corrections"]), len(row["workflow_redirects"])), (2, 2))
        self.assertTrue(row["user_corrections"][0].startswith("step 1:"))

    def test_manual_regress_audit_prompt_pattern(self) -> None:
        row = self.row([rec("user", text("check my HEAD against main to detect edge cases, evals, tests, no regressions"))])
        self.assertEqual(row["patterns"], ["manual-regress-audit-prompt"])

    def test_regress_audit_command_and_plain_prompts_have_no_pattern(self) -> None:
        for prompt in ("/frontier-architect regress-audit HEAD main", "fix the login bug in auth.py"):
            self.assertNotIn("patterns", self.row([rec("user", text(prompt))]))

    def test_system_reminder_text_is_ignored(self) -> None:
        row = self.row([rec("user", text("<system-reminder>no, wrong, stop</system-reminder>")), rec("user", text("fine"))])
        self.assertEqual((row["user_corrections"], row["workflow_redirects"]), ([], []))

    def test_injected_user_records_are_not_corrections(self) -> None:
        meta = {**rec("user", text("Base directory for this skill. Do not stop. no wrong")), "isMeta": True}
        row = self.row([
            rec("user", text("go")), rec("user", text('<task-notification>Agent "x" failed: error, do not retry</task-notification>')), meta])
        self.assertEqual((row["user_corrections"], row["workflow_redirects"]), ([], []))

    def test_row_shape_is_antigravity_row_plus_documented_keys(self) -> None:
        row = self.row([rec("user", text("go")), rec("assistant", text("done"), model="m", usage={"input_tokens": 1, "output_tokens": 2})])
        self.assertEqual([k for k in GEMINI_KEYS if k not in row], [])
        self.assertEqual(sorted(set(row) - set(GEMINI_KEYS)), ["commit_hint_echoed", "hook_blocks", "masked_failures", "masked_samples", "session_id", "token_note", "tokens", "user_rejected", "vendor"])

    def test_log_reads_piped_to_head_are_not_masked_but_runners_still_are(self) -> None:
        fail_text = "Traceback (most recent call last):\nFAILED (errors=1)"
        cmds = ['grep -E "FAIL|ERROR" ci.log | head', "sed -n 1,5p ci.log | head", "python3 - <<'EOF'\nprint(1) | head\nEOF",
                "python3 -m unittest discover | tail -3", "cd x && sh py.sh diagnose.py ci | tail -5"]
        row = self.row([rec("assistant", *[bash(str(i), c) for i, c in enumerate(cmds)]),
                        rec("user", *[result(str(i), fail_text) for i in range(len(cmds))])])
        self.assertEqual(row["masked_failures"], 2)

    def test_only_verifiers_piped_to_head_or_tail_are_masked(self) -> None:
        fail_text = "Traceback (most recent call last):\nFAILED (errors=1)"
        cmds = ["python3 scratch.py | tail -5", "git log --oneline | head", "node build.js | head -20",
                "sh py.sh diagnose.py audit --path x | tail", "sh py.sh plan_engine.py verify slug | tail -4",
                "sh py.sh diagnose.py regress-audit HEAD main | head", "pytest -q | tail -3"]
        row = self.row([rec("assistant", *[bash(str(i), c) for i, c in enumerate(cmds)]),
                        rec("user", *[result(str(i), fail_text) for i in range(len(cmds))])])
        self.assertEqual(row["masked_failures"], 4)


class TestTranscriptSignals(_Base):
    def test_subagent_type_and_model_come_from_the_agent_call(self) -> None:
        row = self.row([rec("assistant", use("1", "Agent", prompt="p", subagent_type="Explore", model="haiku"),
                            use("2", "Task", prompt="q"))])
        self.assertEqual([(s["type"], s["model"]) for s in row["subagents"]], [("Explore", "haiku"), ("general-purpose", "inherit")])

    def test_hook_denials_are_listed_with_the_full_command_and_not_counted_as_failures(self) -> None:
        cmd = "cat > .TODO/p.md <<'EOF'\nbody\nEOF\n" + "python3 -m unittest discover | tail -3 " + "x" * 120
        note = "PreToolUse:Bash hook error: [sh py.sh hook.py]: Rule 12: do not end a verify command with | tail"
        row = self.row([rec("assistant", bash("h", cmd)), rec("user", result("h", note, error=True))])
        self.assertEqual((row["total_failures"], len(row["hook_blocks"])), (0, 1))
        self.assertIn("unittest discover", row["hook_blocks"][0])
        self.assertIn("  - hook_block: step", render.format_rows([row]))

    def test_plan_only_edits_are_flagged_only_when_every_edit_is_under_todo_or_frontier(self) -> None:
        plan = rec("assistant", use("1", "Write", file_path="/r/.TODO/p.md", content="x"))
        win_plan = rec("assistant", use("3", "Write", file_path=r"C:\r\.TODO\p.md", content="x"))
        code = rec("assistant", use("2", "Edit", file_path="/r/src/a.py", old_string="a", new_string="b"))
        self.assertTrue(self.row([plan])["plan_only_edits"])
        self.assertTrue(self.row([win_plan])["plan_only_edits"])
        self.assertNotIn("plan_only_edits", self.row([plan, code]))

    def test_masked_failures_list_the_piped_command_and_render_it(self) -> None:
        cmd = "python -m unittest discover | tail -3"
        row = self.row([rec("assistant", bash("t1", cmd)),
                        rec("user", result("t1", "Traceback (most recent call last):\nFAILED (errors=1)"))])
        self.assertEqual(row["masked_failures"], 1)
        self.assertEqual(len(row["masked_samples"]), 1)
        self.assertIn("unittest", row["masked_samples"][0])
        out = render.format_rows([row])
        self.assertIn("hid a failing exit code", out)
        self.assertIn("  - masked: step", out)

    def test_heavy_token_totals_add_a_note_but_never_change_the_grade(self) -> None:
        row = self.row([rec("assistant", text("x"), usage={"cache_read_input_tokens": 6_000_000, "output_tokens": 300_000})])
        self.assertEqual(row["suggested_grade_cap"], "A")
        self.assertIn("heavy cache reads", row["token_note"])
        self.assertIn("heavy output", row["token_note"])

    def test_malformed_and_unknown_records_do_not_crash(self) -> None:
        row = self.row(["{not json", {"type": "mystery"}, {"type": "user", "message": 5}, rec("assistant", {"type": "tool_use"})])
        self.assertEqual(row["total_failures"], 0)


class TestRender(unittest.TestCase):
    def test_claude_row_adds_vendor_and_tokens_columns_and_token_note(self) -> None:
        r = {"cid": "abcdef123", "steps": 3, "total_failures": 0, "subagents": [], "reads_after_subagent": 0, "suggested_grade_cap": "A",
             "vendor": "claude", "tokens": {"input": 1, "output": 2, "cache_read": 3, "cache_creation": 4}, "token_note": "heavy output (9)",
             "parallel_same_file_edits": [], "repeated_reads": {}, "failure_samples": [], "user_corrections": [], "workflow_redirects": []}
        out = render.format_rows([r, {"cid": "zzz", "missing": True}])
        self.assertIn("| cid | vendor |", out)
        self.assertIn("| abcdef12 | claude | 3 | 0 | 0 | 0 | A | 5 in / 3 cached / 2 out |", out)
        self.assertIn("| zzz | - | MISSING |", out)
        self.assertIn("NOTE abcdef12: heavy output (9)", out)


if __name__ == "__main__":
    unittest.main()
