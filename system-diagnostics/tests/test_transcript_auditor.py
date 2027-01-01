"""Tests for transcript_auditor (isolated tmp brain dir; never touches the real brain)."""

import argparse
import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import transcript_auditor as ta  # noqa: E402


def _write(brain: Path, cid: str, steps: list[dict]) -> None:
    log = brain / cid / ".system_generated" / "logs"
    log.mkdir(parents=True)
    (log / "transcript.jsonl").write_bytes(("\n".join(json.dumps(s) for s in steps) + "\n").encode("utf-8"))


def _planner(*calls: tuple[str, dict]) -> dict:
    return {"type": "PLANNER_RESPONSE", "tool_calls": [{"name": n, "args": a} for n, a in calls]}


class _TranscriptTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.brain = Path(self._tmp.name)


class TestTranscriptAuditorCore(_TranscriptTestBase):

    def test_missing_conversation(self) -> None:
        self.assertTrue(ta.audit_conversation(self.brain, "nope")["missing"])

    def test_failures_models_and_subagent_duplication(self) -> None:
        user_msg = "<USER_REQUEST>\nModel Selection` from A to Fake In User Prompt. No need\n</USER_REQUEST>\n<USER_SETTINGS_CHANGE>\nThe user changed setting `Model Selection` from None to Claude Sonnet 5.5 (Medium). No need to comment\n</USER_SETTINGS_CHANGE>"
        _write(self.brain, "c1", [
            {"type": "USER_INPUT", "content": user_msg},
            _planner(("invoke_subagent", {"TypeName": "research", "Model": "flash"})),
            _planner(("read_file", {"Path": "a.py"}), ("read_file", {"Path": "a.py"})),
            {"type": "GENERIC", "content": "Showing lines 1-5\nModel Selection` from X to Fake Read. No need\n", "status": "DONE"},
            {"type": "GENERIC", "content": "Created At: x\nCommand exited with code 1.\n", "status": "DONE"},
            {"type": "GENERIC", "content": "Showing lines 1-3\nCommand exited with code 1", "status": "DONE"},
            {"type": "GENERIC", "content": "target content not found", "status": "ERROR"},
            {"type": "GENERIC", "content": "file does not exist", "status": "ERROR"},
            {"type": "GENERIC", "content": "Command exited with code 0.", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "c1")
        self.assertEqual(row["failures"], {"cmd_fail": 1, "edit_fail": 1, "read_fail": 1})
        self.assertEqual(row["models"], ["Claude Sonnet 5.5 (Medium)"])
        self.assertEqual(row["reads_after_subagent"], 2)
        self.assertEqual(row["repeated_reads"], {"a.py": 2})
        self.assertEqual(row["suggested_grade_cap"], "B")

    def test_parallel_same_file_edits_flagged(self) -> None:
        _write(self.brain, "c2", [_planner(("edit_file", {"Path": "S.md"}), ("edit_file", {"Path": "S.md"}), ("edit_file", {"Path": "T.md"}))])
        edits = ta.audit_conversation(self.brain, "c2")["parallel_same_file_edits"]
        self.assertEqual(edits, [{"step": 0, "path": "S.md", "calls": 2}])

    def test_grade_cap_thresholds_and_malformed_lines(self) -> None:
        log = self.brain / "c3" / ".system_generated" / "logs"
        log.mkdir(parents=True)
        body = "not json\n" + "\n".join(json.dumps({"type": "GENERIC", "content": ""}) for _ in range(101)) + "\n"
        (log / "transcript.jsonl").write_bytes(body.encode("utf-8"))
        self.assertEqual(ta.audit_conversation(self.brain, "c3")["suggested_grade_cap"], "B")
        body_c = "not json\n" + "\n".join(json.dumps({"type": "GENERIC", "content": ""}) for _ in range(141)) + "\n"
        (log / "transcript.jsonl").write_bytes(body_c.encode("utf-8"))
        self.assertEqual(ta.audit_conversation(self.brain, "c3")["suggested_grade_cap"], "C")

    def test_cmd_latest_and_exit_codes(self) -> None:
        _write(self.brain, "c4", [_planner()])
        ns = argparse.Namespace(cids=None, latest=1, brain_dir=str(self.brain), json=True)
        self.assertEqual(ta.cmd_transcript_audit(ns), 0)
        ns_missing = argparse.Namespace(cids=["zzz"], latest=None, brain_dir=str(self.brain), json=False)
        self.assertEqual(ta.cmd_transcript_audit(ns_missing), 1)

    def test_json_encoded_string_arguments_are_decoded(self) -> None:
        _write(self.brain, "c5", [_planner(("invoke_subagent", {"TypeName": '"research"', "Model": '"flash"'}))])
        sub = ta.audit_conversation(self.brain, "c5")["subagents"][0]
        self.assertEqual((sub["type"], sub["model"]), ("research", "flash"))

    def test_default_brain_dir_honors_env(self) -> None:
        import os
        from unittest.mock import patch
        with patch.dict(os.environ, {"AGY_BRAIN_DIR": self._tmp.name}):
            self.assertEqual(ta.default_brain_dir(), Path(self._tmp.name))

    def test_subagent_completion_clears_pending_and_ignores_edited_or_new_reads(self) -> None:
        _write(self.brain, "sub-1", [_planner(("read_file", {"Path": "already.py"}), ("read_file", {"Path": "edited.py"}))])
        _write(self.brain, "parent-1", [
            _planner(("invoke_subagent", {"TypeName": "research", "Model": "flash"})),
            {"type": "GENERIC", "content": '{"conversationId": "sub-1"}', "status": "DONE"},
            {"type": "SYSTEM_MESSAGE", "content": "[Message] sender=sub-1 content=summary", "status": "DONE"},
            _planner(
                ("read_file", {"Path": "fresh.py"}),
                ("read_file", {"Path": "edited.py"}),
                ("edit_file", {"Path": "edited.py", "Target": "a", "Replacement": "b"}),
                ("read_file", {"Path": "already.py"}),
            ),
        ])
        row = ta.audit_conversation(self.brain, "parent-1")
        self.assertEqual(row["reads_while_pending"], 0)
        self.assertEqual(row["subagent_overlap_reads"], 1)
        self.assertEqual(row["reads_after_subagent"], 1)

    def test_reads_while_pending_and_markdown_dup_reads_flag(self) -> None:
        _write(self.brain, "parent-2", [
            _planner(("invoke_subagent", {"TypeName": "research", "Model": "flash"})),
            _planner(
                ("read_file", {"Path": "a.py"}), ("read_file", {"Path": "b.py"}),
                ("read_file", {"Path": "c.py"}), ("read_file", {"Path": "d.py"}),
                ("read_file", {"Path": "e.py"}),
            ),
        ])
        row = ta.audit_conversation(self.brain, "parent-2")
        self.assertEqual(row["reads_while_pending"], 5)
        self.assertEqual(row["reads_after_subagent"], 5)
        md = ta.format_markdown([row])
        self.assertIn("| dup reads |", md)
        self.assertIn("5 subagent duplicate reads (5 pending + 0 unedited overlap)", md)

    def test_prefix_and_comma_separated_cids(self) -> None:
        _write(self.brain, "20aa8189-94b2-4ab5", [_planner()])
        _write(self.brain, "7dba2e24-97af-455c", [_planner()])
        resolved = ta._resolve_cids(self.brain, ["20aa8189,7dba2e24"], None)
        self.assertEqual(resolved, ["20aa8189-94b2-4ab5", "7dba2e24-97af-455c"])

    def test_whitespace_joined_cids_are_split(self) -> None:
        _write(self.brain, "20aa8189-94b2-4ab5", [_planner()])
        _write(self.brain, "7dba2e24-97af-455c", [_planner()])
        resolved = ta._resolve_cids(self.brain, ["20aa8189 7dba2e24, 20aa8189"], None)
        self.assertEqual(resolved, ["20aa8189-94b2-4ab5", "7dba2e24-97af-455c", "20aa8189-94b2-4ab5"])

    def test_latest_prefers_substantive_conversations(self) -> None:
        import os
        import time
        _write(self.brain, "older-long", [_planner() for _ in range(7)])
        _write(self.brain, "newer-short", [_planner(), _planner()])
        old_log = self.brain / "older-long" / ".system_generated" / "logs" / "transcript.jsonl"
        new_log = self.brain / "newer-short" / ".system_generated" / "logs" / "transcript.jsonl"
        now = time.time()
        os.utime(old_log, (now - 100, now - 100))
        os.utime(new_log, (now, now))
        self.assertEqual(ta._resolve_cids(self.brain, None, 1, min_steps=6), ["older-long"])


    def test_markdown_includes_fail_repeat_and_correction(self) -> None:
        _write(self.brain, "diag-1", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nNo, fix parser instead\n</USER_REQUEST>"},
            _planner(("read_file", {"Path": "foo.py"}), ("read_file", {"Path": "foo.py"})),
            _planner(("run_command", {"CommandLine": "pytest tests/test_foo.py"})),
            {"type": "GENERIC", "content": "Created At: x\nCommand exited with code 1.\nCommand output:\nAssertionError: boom\nLog: file:///x.log\n</SYSTEM_MESSAGE>\n", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "diag-1")
        self.assertEqual(len(row["failure_samples"]), 1)
        self.assertEqual(len(row["user_corrections"]), 1)
        md = ta.format_markdown([row])
        self.assertIn("- FAIL diag-1:", md)
        self.assertIn("AssertionError: boom", md)
        self.assertNotIn("</SYSTEM_MESSAGE>", md)
        self.assertIn("- REPEAT diag-1: foo.py (2x)", md)
        self.assertIn("- CORRECTION diag-1: step 0: No, fix parser instead", md)


class TestTranscriptAuditorSignals(_TranscriptTestBase):
    def test_git_grep_exit_1_not_counted_as_cmd_fail(self) -> None:
        _write(self.brain, "grep-1", [
            _planner(("run_command", {"CommandLine": 'git grep -n "missing_sym" src/'})),
            {"type": "GENERIC", "content": "Command exited with code 1.\nNo output from the command.\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": 'git -C repo grep -n "missing_sym" src/'})),
            {"type": "GENERIC", "content": "Command exited with code 1.\nCommand output:\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": 'git grep -n --bad-flag src/'})),
            {"type": "GENERIC", "content": "Command exited with code 1.\nerror: unknown switch `bad-flag'\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": 'git grep -n "[" src/'})),
            {"type": "GENERIC", "content": "Command exited with code 2.\nfatal: bad pattern\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "pytest tests/"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\n1 failed\n", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "grep-1")
        self.assertEqual(row["failures"], {"cmd_fail": 3})
        self.assertEqual(row["total_failures"], 3)

        import transcript_claude as tc
        self.assertIsNone(tc._result_failure("run_command", 'git grep -n "missing"', "Exit code 1", True))
        self.assertEqual(
            tc._result_failure("run_command", 'git grep -n --bad', "Exit code 1\nerror: unknown switch", True),
            "cmd_fail",
        )

    def test_parallel_call_target_attribution_and_audit_catch_exclusion(self) -> None:
        _write(self.brain, "fifo-1", [
            _planner(("read_file", {"Path": "missing.py"}), ("run_command", {"CommandLine": "git status -s"})),
            {"type": "GENERIC", "content": "file does not exist", "status": "ERROR"},
            {"type": "GENERIC", "content": "Command exited with code 0.\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python skills/system-diagnostics/scripts/diagnose.py audit --path a.py"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\n[audit] DEFECTS_FOUND\n", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "fifo-1")
        self.assertEqual(row["failures"], {"read_fail": 1})
        self.assertEqual(row["total_failures"], 1)
        self.assertEqual(row["audit_catches"], 1)
        self.assertIn("read_fail (missing.py)", row["failure_samples"][0])

    def test_scan_audit_catch_vs_traceback_and_empty_pending_calls(self) -> None:
        _write(self.brain, "scan-1", [
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python skills/system-diagnostics/scripts/diagnose.py scan --path src/"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\n[scan] DEFECTS_FOUND\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python skills/system-diagnostics/scripts/diagnose.py scan --path src/"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\nTraceback (most recent call last):\n", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "scan-1")
        self.assertEqual(row["audit_catches"], 1)
        self.assertEqual(row["failures"], {"cmd_fail": 2})

    def test_background_task_attribution_beyond_400_chars(self) -> None:
        long_pad = "INFO line\n" * 50
        _write(self.brain, "bg-1", [
            _planner(("run_command", {"CommandLine": "pytest tests/test_slow.py"})),
            {"type": "GENERIC", "content": "Command running in the background with task id: task-1", "status": "DONE"},
            _planner(("edit_file", {"Path": "src/other.py"})),
            {"type": "GENERIC", "content": "Applied edit", "status": "DONE"},
            {"type": "SYSTEM_MESSAGE", "content": f"<SYSTEM_MESSAGE>\nsender=bg-1/task-1\n{long_pad}Command exited with code 1.\nAssertionError: bg fail\n</SYSTEM_MESSAGE>", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "bg-1")
        self.assertEqual(row["failures"], {"cmd_fail": 1})
        self.assertIn("pytest tests/test_slow.py", row["failure_samples"][0])
        self.assertNotIn("other.py", row["failure_samples"][0])

    def test_step0_spec_prose_with_instead_not_flagged_as_correction(self) -> None:
        _write(self.brain, "spec-1", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nImplement Wagtail hybrid CMS instead of duplicating JSON tables, and do not break existing routes.\n</USER_REQUEST>"},
            _planner(("read_file", {"Path": "app.py"})),
        ])
        row = ta.audit_conversation(self.brain, "spec-1")
        self.assertEqual(row["user_corrections"], [])

    def test_flags_cdp_fallbacks_repeat_changelog_and_read_fail_guesses(self) -> None:
        _write(self.brain, "waste-1", [
            _planner(("read_file", {"Path": "missing1.py"}), ("read_file", {"Path": "missing2.py"})),
            {"type": "GENERIC", "content": "file does not exist", "status": "ERROR"},
            {"type": "GENERIC", "content": "file does not exist", "status": "ERROR"},
            _planner(("run_command", {"CommandLine": "python diagnose.py changelog add --title A"})),
            {"type": "GENERIC", "content": "[CDP] Live connection failed (TimeoutError).", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python diagnose.py changelog add --title B"})),
            {"type": "GENERIC", "content": "Command exited with code 0.", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "waste-1")
        self.assertEqual(row["cdp_live_fallbacks"], 1)
        self.assertEqual(row["changelog_adds"], 2)
        md = ta.format_markdown([row])
        self.assertIn("CDP --live->headless fallback", md)
        self.assertIn("2 changelog add calls", md)
        self.assertIn("2 read_fail path-guess errors", md)

    def test_live_no_fallback_failure_not_counted_as_headless_fallback(self) -> None:
        _write(self.brain, "live-fail-1", [
            _planner(("run_command", {"CommandLine": "python diagnose.py ui --live --capture-runtime"})),
            {"type": "GENERIC", "content": "[CDP] Live connection failed (TimeoutError: timed out).", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "live-fail-1")
        self.assertEqual(row["cdp_live_fallbacks"], 0)
        self.assertEqual(row["cdp_live_failures"], 1)
        md = ta.format_markdown([row])
        self.assertNotIn("CDP --live->headless fallback", md)
        self.assertIn("CDP --live handshake failure", md)

    def test_workflow_redirects_separated_and_schedule_flagged(self) -> None:
        _write(self.brain, "redirect-1", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nContinue plan\n</USER_REQUEST>"},
            _planner(("invoke_subagent", {"TypeName": "research", "Model": "flash"})),
            _planner(("schedule", {"DurationSeconds": 60, "Prompt": "wait"})),
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nYou don't seem to have used hydrogen agent at all, change to it now\n</USER_REQUEST>"},
        ])
        row = ta.audit_conversation(self.brain, "redirect-1")
        self.assertEqual(row["user_corrections"], [])
        self.assertEqual(len(row["workflow_redirects"]), 1)
        self.assertEqual(row["schedule_while_subagent"], 1)
        md = ta.format_markdown([row])
        self.assertIn("- REDIRECT redirect:", md)
        self.assertIn("schedule timer(s) while subagent pending", md)

    def test_bug_symptom_overrides_workflow_redirect_and_completed_subagent_no_schedule_flag(self) -> None:
        _write(self.brain, "redirect-2", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nContinue plan\n</USER_REQUEST>"},
            _planner(("invoke_subagent", {"TypeName": "research", "Model": "flash"})),
            {"type": "TOOL_RESPONSE", "content": "conversationId: sub-1"},
            {"type": "SYSTEM_MESSAGE", "content": "[Message] sender=sub-1 content=done", "status": "DONE"},
            _planner(("schedule", {"DurationSeconds": 60, "Prompt": "later"})),
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nNo, the agent crashed with an error\n</USER_REQUEST>"},
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nCan you ask the research agent to check docs?\n</USER_REQUEST>"},
        ])
        row = ta.audit_conversation(self.brain, "redirect-2")
        self.assertEqual(row["workflow_redirects"], [])
        self.assertEqual(len(row["user_corrections"]), 1)
        self.assertEqual(row["schedule_while_subagent"], 0)

    def test_grade_cap_respects_failures_and_tracks_debug_retro(self) -> None:
        _write(self.brain, "fail-cap-b", [
            _planner(("run_command", {"CommandLine": "pytest a"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
        ])
        _write(self.brain, "fail-cap-c", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\n/app-debugger fix bug\n</USER_REQUEST>"},
            _planner(("run_command", {"CommandLine": "python diagnose.py debug-retro --symptom s --cause c"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
        ])
        row_b = ta.audit_conversation(self.brain, "fail-cap-b")
        row_c = ta.audit_conversation(self.brain, "fail-cap-c")
        self.assertEqual(row_b["suggested_grade_cap"], "B")
        self.assertFalse(row_b["has_debug_retro"])
        self.assertEqual(row_c["suggested_grade_cap"], "C")
        self.assertTrue(row_c["has_debug_retro"])

    def test_markdown_flags_unescalated_thrash_only_without_debug_retro(self) -> None:
        _write(self.brain, "thrash-no-dbg", [
            _planner(("run_command", {"CommandLine": "pytest a"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
        ])
        _write(self.brain, "thrash-with-dbg", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\n/app-debugger fix\n</USER_REQUEST>"},
            _planner(("run_command", {"CommandLine": "pytest a"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
            {"type": "GENERIC", "content": "Command exited with code 1.\n", "status": "DONE"},
        ])
        md = ta.format_markdown([
            ta.audit_conversation(self.brain, "thrash-no-dbg"),
            ta.audit_conversation(self.brain, "thrash-with-dbg"),
        ])
        self.assertIn("FLAG thrash-n: 4 failures without /app-debugger or debug-retro (unescalated thrash)", md)
        self.assertNotIn("FLAG thrash-w:", md)

    def test_ignores_cdp_text_in_reads_and_exempts_probe_verify_audit_catches(self) -> None:
        _write(self.brain, "clean-probe-run", [
            _planner(("read_file", {"Path": "test_transcript_auditor.py"})),
            {"type": "GENERIC", "content": "Showing lines 1-20 of 50\n[CDP] Falling back to isolated headless browser", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python -m unittest discover -s tests"})),
            {"type": "GENERIC", "content": "[CDP] Falling back to isolated headless browser\nCommand exited with code 0.", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python diagnose.py changelog add --help"})),
            {"type": "GENERIC", "content": "usage: diagnose.py changelog add", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "Select-String -Path C:\\brain\\.system_generated\\tasks\\task-1.log -Pattern FAIL"})),
            {"type": "GENERIC", "content": "[CDP] Falling back to isolated headless browser\nCommand exited with code 0.", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python diagnose.py probe run my_probe"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\n[✗] Diagnostic Probe: my_probe", "status": "DONE"},
            _planner(("run_command", {"CommandLine": ".venv\\Scripts\\python.exe $diag surface --verify"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\nSurface mismatch", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "clean-probe-run")
        self.assertEqual(row["cdp_live_fallbacks"], 0)
        self.assertEqual(row["changelog_adds"], 0)
        self.assertEqual(row["total_failures"], 0)
        self.assertEqual(row["audit_catches"], 2)

    def test_cli_usage_errors_are_cmd_fail_and_failed_changelog_add_not_counted(self) -> None:
        _write(self.brain, "cli-err-1", [
            _planner(("run_command", {"CommandLine": "python diagnose.py audit --path a.py --no-tests"})),
            {"type": "GENERIC", "content": "Command exited with code 2.\nusage: diagnose.py\ndiagnose.py: error: unrecognized arguments: --no-tests\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python diagnose.py scan --path . ; plan_engine.py retrospective --hypotheses '1:text'"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\nplan_engine.py retrospective: error: argument --hypotheses: invalid int value: '1:text'\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python diagnose.py changelog add --category Fixed"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\ndiagnose.py changelog add: error: the following arguments are required: --title\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python diagnose.py changelog add --title Done ; python diagnose.py scan --strict"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\n[changelog add] Added entry to CHANGELOG.md\n[scan] DEFECTS_FOUND\n", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "cli-err-1")
        self.assertEqual(row["failures"], {"cmd_fail": 3})
        self.assertEqual(row["audit_catches"], 1)
        self.assertEqual(row["changelog_adds"], 1)

    def test_background_changelog_add_not_double_counted(self) -> None:
        _write(self.brain, "bg-changelog-1", [
            _planner(("run_command", {"CommandLine": "python diagnose.py changelog add --title Done"})),
            {"type": "GENERIC", "content": "Background command started. TaskId: task-99\n", "status": "RUNNING"},
            {"type": "SYSTEM_MESSAGE", "content": "sender=task-99\nCommand exited with code 0.\n[changelog add] Added entry to CHANGELOG.md\n", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "bg-changelog-1")
        self.assertEqual(row["changelog_adds"], 1)
        self.assertEqual(row["total_failures"], 0)

    def test_broken_pipe_select_object_failed_snippet_and_zero_fail_grade_cap(self) -> None:
        self.assertEqual(ta.compute_grade_cap(106, 0), "B")
        self.assertEqual(ta.compute_grade_cap(106, 2), "C")
        self.assertEqual(ta.compute_grade_cap(145, 0), "C")
        _write(self.brain, "pipe-1", [
            _planner(("run_command", {"CommandLine": "python diagnose.py surface --show-ids | Select-Object -First 80"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\n#btn-save\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python -m unittest discover tests"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\nRan 1027 tests in 300s\nFAILED (failures=2)\nmoov atom not found\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "pytest tests/a.py"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\nAssertionError: broken\n", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "pipe-1")
        self.assertEqual(row["audit_catches"], 1)
        self.assertEqual(row["failures"], {"cmd_fail": 1})
        self.assertEqual(row["total_failures"], 1)
        self.assertIn("AssertionError: broken", row["failure_samples"][0])

    def test_chained_unittest_hook_fail_and_doc_only_overlap_exemption(self) -> None:
        _write(self.brain, "sub-a", [_planner(("read_file", {"Path": "src/a.py"}), ("read_file", {"Path": "src/b.py"}))])
        _write(self.brain, "plan-doc", [
            _planner(("invoke_subagent", {"TypeName": "research", "Model": "flash"})),
            {"type": "GENERIC", "content": '{"conversationId": "sub-a"}', "status": "DONE"},
            {"type": "SYSTEM_MESSAGE", "content": "[Message] sender=sub-a content=done", "status": "DONE"},
            _planner(("read_file", {"Path": "src/a.py"}), ("write_file", {"Path": ".TODO/step_2.md"})),
            {"type": "GENERIC", "content": "tool call denied by pre-tool hook", "status": "ERROR"},
            _planner(("run_command", {"CommandLine": "python -m unittest tests/a.py ; python diagnose.py audit --path a.py"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\nFAILED (failures=1)\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python skills/system-diagnostics/scripts/diagnose.py audit --path a.py"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\ncan't open file 'diagnose.py'\n", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "plan-doc")
        self.assertEqual(row["subagent_overlap_reads"], 0)
        self.assertEqual(row["audit_catches"], 1)
        self.assertEqual(row["failures"], {"hook_fail": 1, "cmd_fail": 1})

    def test_observed_models_and_get_childitem_silently_continue_exempt(self) -> None:
        _write(self.brain, "orch-1", [
            {"type": "PLANNER_RESPONSE", "model": "gemini-4-neon-medium", "tool_calls": [
                {"name": "run_command", "args": {"CommandLine": "Get-ChildItem -Force .plan, .TODO -ErrorAction SilentlyContinue"}},
            ]},
            {"type": "GENERIC", "content": "Command exited with code 1.\n.TODO/step_3.md\n", "status": "DONE"},
            {"type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen-high", "tool_calls": [
                {"name": "read_file", "args": {"Path": "a.py"}},
            ]},
            {"type": "GENERIC", "content": "Showing lines 1-5 of 5", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "orch-1")
        self.assertEqual(row["models"], ["gemini-4-neon-medium", "gemini-4-hydrogen-high"])
        self.assertEqual(row["observed_models"], ["gemini-4-neon-medium", "gemini-4-hydrogen-high"])
        self.assertEqual(row["total_failures"], 0)

    def test_conversation_id_in_read_output_without_subagent_not_counted_as_pending(self) -> None:
        _write(self.brain, "read-cid-1", [
            _planner(("read_file", {"Path": "tests/test_transcript_auditor.py"})),
            {"type": "GENERIC", "content": 'Showing lines 1-20 of 20\n{"conversationId": "sub-fake"}', "status": "DONE"},
            _planner(("read_file", {"Path": "a.py"}), ("read_file", {"Path": "b.py"})),
            {"type": "GENERIC", "content": "Showing lines 1-5 of 5", "status": "DONE"},
            {"type": "GENERIC", "content": "Showing lines 1-5 of 5", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "read-cid-1")
        self.assertEqual(row["subagents"], [])
        self.assertEqual(row["reads_while_pending"], 0)
        self.assertEqual(row["reads_after_subagent"], 0)

    def test_probe_failed_classified_as_audit_catch_and_single_orchestrator_cycle_exempt(self) -> None:
        _write(self.brain, "probe-orch", [
            _planner(("exit_plan_mode", {})),
            _planner(("enter_plan_mode", {"reason": "plan review due"})),
            _planner(("exit_plan_mode", {})),
            _planner(("run_command", {"CommandLine": "python skills/system-diagnostics/scripts/diagnose.py probe run seam ; if ($LASTEXITCODE -ne 0) { throw 'probe failed' }"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\nFullyQualifiedErrorId : probe failed\n", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "probe-orch")
        self.assertEqual(row["audit_catches"], 1)
        self.assertEqual(row["total_failures"], 0)
        self.assertEqual(row["plan_mode_calls"], 0)

        _write(self.brain, "plan-handoffs", [
            _planner(("enter_plan_mode", {"reason": "a"})),
            _planner(("exit_plan_mode", {})),
            _planner(("enter_plan_mode", {"reason": "b"})),
            _planner(("exit_plan_mode", {})),
            _planner(("enter_plan_mode", {"reason": "c"})),
            _planner(("exit_plan_mode", {})),
            _planner(("exit_plan_mode", {})),
        ])
        self.assertEqual(ta.audit_conversation(self.brain, "plan-handoffs")["plan_mode_calls"], 0)

        _write(self.brain, "replan-loop", [
            _planner(("enter_plan_mode", {"reason": "a"})),
            _planner(("enter_plan_mode", {"reason": "b"})),
            _planner(("enter_plan_mode", {"reason": "c"})),
            _planner(("enter_plan_mode", {"reason": "d"})),
            _planner(("enter_plan_mode", {"reason": "e"})),
        ])
        self.assertEqual(ta.audit_conversation(self.brain, "replan-loop")["plan_mode_calls"], 2)

        _write(self.brain, "help-question", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>start</USER_REQUEST>"},
            {"type": "USER_INPUT", "content": "help, I think I miss something (I thought the new branch was clean, so not sure what happen) . git checkout"},
        ])
        self.assertEqual(ta.audit_conversation(self.brain, "help-question")["user_corrections"], [])

    def test_truncated_and_failfast_unittest_classified_as_audit_catch(self) -> None:
        _write(self.brain, "tdd-trunc", [
            _planner(("run_command", {"CommandLine": "python -m unittest discover -s tests -p \"test_*.py\" -f"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\n{\"result\": 2}\n]", "status": "DONE"},
            _planner(("run_command", {"CommandLine": ".venv\\Scripts\\python.exe -m unittest tests/test_e2e.py"})),
            {"type": "GENERIC", "content": "Tool is running as a background task with task id: tdd-trunc/task-1", "status": "RUNNING"},
            {"type": "SYSTEM_MESSAGE", "content": "<SYSTEM_MESSAGE>\nsender=tdd-trunc/task-1\nThe tool's output was truncated due to being too long.\nCommand exited with code 1.\n[mov,mp4] moov atom not found\n</SYSTEM_MESSAGE>", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python -m unittest tests/missing.py -f"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\nModuleNotFoundError: No module named 'tests.missing'\n", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "tdd-trunc")
        self.assertEqual(row["audit_catches"], 2)
        self.assertEqual(row["total_failures"], 1)

    def test_truncated_background_diagnose_tests_and_audit_are_audit_catch(self) -> None:
        _write(self.brain, "diag-trunc", [
            _planner(("run_command", {"CommandLine": "sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py tests tests/test_core.py"})),
            {"type": "GENERIC", "content": "Tool is running as a background task with task id: diag-trunc/task-1", "status": "RUNNING"},
            {"type": "SYSTEM_MESSAGE", "content": "<SYSTEM_MESSAGE>\nsender=diag-trunc/task-1\nThe tool's output was truncated due to being too long.\nCommand exited with code 1.\nTraceback (most recent call last):\nAssertionError: mismatch\n</SYSTEM_MESSAGE>", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py audit --path src/mod.py"})),
            {"type": "GENERIC", "content": "Tool is running as a background task with task id: diag-trunc/task-2", "status": "RUNNING"},
            {"type": "SYSTEM_MESSAGE", "content": "<SYSTEM_MESSAGE>\nsender=diag-trunc/task-2\nThe tool's output was truncated due to being too long.\nCommand exited with code 1.\nTraceback (most recent call last):\nline check failed\n</SYSTEM_MESSAGE>", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "sh frontier-architect/scripts/py.sh system-diagnostics/scripts/diagnose.py tests tests/missing.py"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\nModuleNotFoundError: No module named 'tests.missing'\n", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "diag-trunc")
        self.assertEqual(row["audit_catches"], 2)
        self.assertEqual(row["total_failures"], 1)

    def test_awaiting_user_answer_and_last_tool_tracking(self) -> None:
        _write(self.brain, "paused-ask", [
            _planner(("read_file", {"Path": "a.py"})),
            {"type": "GENERIC", "content": "Showing lines 1-5 of 5", "status": "DONE"},
            _planner(("ask_question", {"questions": [{"question": "Proceed?", "options": ["Yes"]}]})),
        ])
        row = ta.audit_conversation(self.brain, "paused-ask")
        self.assertTrue(row["awaiting_user_answer"])
        self.assertEqual(row["last_tool"], "ask_question")
        self.assertIn("PAUSED paused-a: awaiting user answer on ask_question", ta.format_markdown([row]))

        _write(self.brain, "answered-ask", [
            _planner(("ask_question", {"questions": [{"question": "Proceed?", "options": ["Yes"]}]})),
            {"type": "GENERIC", "content": "A1: Yes", "status": "DONE"},
            _planner(("write_file", {"Path": ".TODO/plan.md"})),
            {"type": "GENERIC", "content": "Created file.", "status": "DONE"},
        ])
        row2 = ta.audit_conversation(self.brain, "answered-ask")
        self.assertFalse(row2.get("awaiting_user_answer"))
        self.assertEqual(row2["last_tool"], "write_file")
        self.assertNotIn("PAUSED ", ta.format_markdown([row2]))

    def test_parallel_write_and_edit_windows_path_normalization(self) -> None:
        _write(self.brain, "win-par", [
            _planner(
                ("write_file", {"Path": r"C:\Repo\Sub\File.py"}),
                ("edit_file", {"Path": "c:/repo/sub/file.py"}),
                ("write_file", {"Path": "C:/Repo/Sub/Other.py"}),
            ),
        ])
        edits = ta.audit_conversation(self.brain, "win-par")["parallel_same_file_edits"]
        self.assertEqual(edits, [{"step": 0, "path": r"C:\Repo\Sub\File.py", "calls": 2}])

    def test_schedule_while_non_research_subagent_flagged(self) -> None:
        _write(self.brain, "browser-sub", [
            _planner(("invoke_subagent", {"TypeName": "browser", "Model": "inherit"})),
            {"type": "GENERIC", "content": '{"conversationId": "sub-b"}', "status": "DONE"},
            _planner(("read_file", {"Path": "local.py"}), ("schedule", {"DurationSeconds": 30, "Prompt": "poll"})),
            {"type": "SYSTEM_MESSAGE", "content": "[Message] sender=sub-b content=done", "status": "DONE"},
            _planner(("schedule", {"DurationSeconds": 30, "Prompt": "after"})),
        ])
        row = ta.audit_conversation(self.brain, "browser-sub")
        self.assertEqual(row["schedule_while_subagent"], 1)
        self.assertEqual(row["reads_while_pending"], 0)

    def test_debug_retro_not_falsely_triggered_by_prose_or_help(self) -> None:
        _write(self.brain, "dbg-missing", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\n/app-debugger fix camera feed\n</USER_REQUEST>"},
            _planner(("run_command", {"CommandLine": 'git grep -n "debug-retro"'})),
            {"type": "GENERIC", "content": "Command exited with code 0.\n", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "python diagnose.py debug-retro --help"})),
            {"type": "GENERIC", "content": "usage: diagnose.py debug-retro\n", "status": "DONE"},
            *[_planner(("read_file", {"Path": f"f{i}.py"})) for i in range(16)],
        ])
        _write(self.brain, "retro-mention", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\n/frontier-architect retrospect how can we improve /app-debugger\n</USER_REQUEST>"},
            *[_planner(("read_file", {"Path": f"r{i}.py"})) for i in range(20)],
        ])
        _write(self.brain, "dbg-logged", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\n/app-debugger fix camera\n</USER_REQUEST>"},
            _planner(("run_command", {"CommandLine": ".venv\\Scripts\\python.exe run_diagnose.py debug-retro --symptom s --cause c"})),
            {"type": "GENERIC", "content": "Command exited with code 0.\n", "status": "DONE"},
        ])
        row_miss = ta.audit_conversation(self.brain, "dbg-missing")
        row_retro = ta.audit_conversation(self.brain, "retro-mention")
        row_logged = ta.audit_conversation(self.brain, "dbg-logged")
        self.assertFalse(row_miss["has_debug_retro"])
        self.assertTrue(row_miss["is_debug_session"])
        self.assertIn("missing diagnose.py debug-retro closeout", ta.format_markdown([row_miss]))
        self.assertFalse(row_retro["has_debug_retro"])
        self.assertFalse(row_retro.get("is_debug_session", False))
        self.assertNotIn("missing diagnose.py debug-retro closeout", ta.format_markdown([row_retro]))
        self.assertTrue(row_logged["has_debug_retro"])
        self.assertTrue(row_logged["is_debug_session"])

    def test_flags_multi_milestone_collapse_risk_over_200_steps(self) -> None:
        _write(self.brain, "collapse-1", [
            *[_planner(("enter_plan_mode", {})) for _ in range(4)],
            *[{"type": "GENERIC", "content": "ok"} for _ in range(200)],
        ])
        row = ta.audit_conversation(self.brain, "collapse-1")
        md = ta.format_markdown([row])
        self.assertIn("multi-milestone collapse risk", md)

    def test_plan_only_edits_suppress_missing_commit_hint_flag(self) -> None:
        _write(self.brain, "preplan-only", [
            _planner(("write_file", {"Path": ".TODO/step_4.md"})),
            {"type": "GENERIC", "content": "Created file.", "status": "DONE"},
            _planner(("write_file", {"Path": "C:\\Users\\User\\.gemini\\antigravity\\brain\\b1\\preplan.md"})),
            {"type": "GENERIC", "content": "Created file.", "status": "DONE"},
        ])
        _write(self.brain, "code-no-hint", [
            _planner(("edit_file", {"Path": "dashboard/app.py"})),
            {"type": "GENERIC", "content": "Made 1 replacement", "status": "DONE"},
        ])
        row_pre = ta.audit_conversation(self.brain, "preplan-only")
        row_code = ta.audit_conversation(self.brain, "code-no-hint")
        self.assertTrue(row_pre.get("plan_only_edits"))
        self.assertFalse(row_code.get("plan_only_edits", False))
        md = ta.format_markdown([row_pre, row_code])
        self.assertNotIn("FLAG preplan-", md)
        self.assertIn("FLAG code-no-: 1 file edit/write call(s) without commit-hint block", md)

    def test_positional_cids_merge_with_flag_cids(self) -> None:
        import contextlib
        import io
        _write(self.brain, "pos-1111-aaaa", [_planner()])
        _write(self.brain, "flag-2222-bbbb", [_planner()])
        parser = argparse.ArgumentParser()
        ta.register_parser(parser.add_subparsers(dest="cmd"))
        ns_pos = parser.parse_args(["transcript-audit", "pos-1111", "flag-2222", "--brain-dir", str(self.brain), "--json"])
        out_pos = io.StringIO()
        with contextlib.redirect_stdout(out_pos):
            self.assertEqual(ta.cmd_transcript_audit(ns_pos), 0)
        self.assertEqual([r["cid"] for r in json.loads(out_pos.getvalue())], ["pos-1111-aaaa", "flag-2222-bbbb"])

        ns_both = parser.parse_args(["transcript-audit", "pos-1111", "--cids", "flag-2222", "--brain-dir", str(self.brain), "--json"])
        out_both = io.StringIO()
        with contextlib.redirect_stdout(out_both):
            self.assertEqual(ta.cmd_transcript_audit(ns_both), 0)
        self.assertEqual([r["cid"] for r in json.loads(out_both.getvalue())], ["pos-1111-aaaa", "flag-2222-bbbb"])

    def test_message_first_commit_hint_detected_for_gemini_and_claude(self) -> None:
        import transcript_claude as tc

        samples = (
            "feat(demo): ship fix\n\nVerification: sh py.sh diagnose.py tests (exit 0)\n\nfiles: 2 (1 new: a.py)\ncommit: diagnose.py commit-hint --commit deadbeef",
            "feat(demo): ship fix\n\nfiles: 1\nVerification: make test",
            "Suggested Commit: feat(demo): ship fix",
            "Run commit-hint --commit cafe1234 after review.",
            "Run commit-hint --root . --commit cafe1234 after review.",
            'Run commit-hint --why "two words" --json --commit cafe1234 after review.',
            "feat(demo): ship fix\n\ncommit: commit-hint --commit 0123abcd",
        )
        for idx, msg in enumerate(samples):
            cid = f"mf-hint-{idx}"
            _write(self.brain, cid, [
                _planner(("edit_file", {"Path": "src/app.py"})),
                {"type": "GENERIC", "content": "Made 1 replacement", "status": "DONE"},
                {"type": "PLANNER_RESPONSE", "content": msg},
            ])
            row = ta.audit_conversation(self.brain, cid)
            self.assertTrue(row["has_commit_hint"], msg)
            self.assertNotIn("without commit-hint block", ta.format_markdown([row]), msg)
            self.assertIn("commit_hint", tc._text_markers("assistant", msg), msg)
            self.assertNotIn("commit_hint", tc._text_markers("user", msg), msg)

        self.assertNotIn("commit_hint", tc._text_markers("assistant", "commit-hint prints the text; other-tool --commit is unrelated"))
        plain = "Updated profiles: everything passed and I can commit later."
        _write(self.brain, "mf-hint-neg", [
            _planner(("edit_file", {"Path": "src/app.py"})),
            {"type": "GENERIC", "content": "Made 1 replacement", "status": "DONE"},
            {"type": "PLANNER_RESPONSE", "content": plain},
        ])
        row_neg = ta.audit_conversation(self.brain, "mf-hint-neg")
        self.assertFalse(row_neg["has_commit_hint"])
        self.assertIn("without commit-hint block", ta.format_markdown([row_neg]))
        self.assertNotIn("commit_hint", tc._text_markers("assistant", plain))

    def test_truncated_bg_diagnose_tests_variants_are_audit_catch(self) -> None:
        pad = "ok line\n" * 170  # >1200 chars before truncation marker
        _write(self.brain, "diag-bg-m5", [
            _planner(("run_command", {"CommandLine": "python system-diagnostics/scripts/run_diagnose.py tests tests/test_a.py"})),
            {"type": "GENERIC", "content": "Tool is running as a background task with task id: diag-bg-m5/task-1", "status": "RUNNING"},
            {"type": "SYSTEM_MESSAGE", "content": "<SYSTEM_MESSAGE>\nsender=diag-bg-m5/task-1\nThe tool's output was truncated due to being too long.\nCommand exited with code 1.\n</SYSTEM_MESSAGE>", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "& $py $diag tests tests/test_b.py"})),
            {"type": "GENERIC", "content": "Tool is running as a background task with task id: diag-bg-m5/task-2", "status": "RUNNING"},
            {"type": "SYSTEM_MESSAGE", "content": f"<SYSTEM_MESSAGE>\nsender=diag-bg-m5/task-2\nCommand exited with code 1.\n{pad}The tool's output was truncated due to being too long.\nNo such file or directory\nModuleNotFoundError: inside fixture\n</SYSTEM_MESSAGE>", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "sh py.sh system-diagnostics/scripts/diagnose.py tests"})),
            {"type": "GENERIC", "content": "Tool is running as a background task with task id: diag-bg-m5/task-3", "status": "RUNNING"},
            {"type": "SYSTEM_MESSAGE", "content": f"<SYSTEM_MESSAGE>\nsender=diag-bg-m5/task-3\nThe tool's output was truncated due to being too long.\n{'x' * 2600}\nCommand exited with code 1.\n</SYSTEM_MESSAGE>", "status": "DONE"},
            _planner(("run_command", {"CommandLine": "sh py.sh system-diagnostics/scripts/diagnose.py tests"})),
            {"type": "GENERIC", "content": "Command exited with code 1.\ncan't open file 'diagnose.py'\nThe tool's output was truncated due to being too long.\n", "status": "DONE"},
        ])
        row = ta.audit_conversation(self.brain, "diag-bg-m5")
        self.assertEqual(row["audit_catches"], 3)
        self.assertEqual(row["total_failures"], 1)

    def test_user_cancelled_session_without_commits_skips_commit_hint_flag(self) -> None:
        _write(self.brain, "cancel-btn", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nFix the cancel button bug\n</USER_REQUEST>"},
            _planner(("edit_file", {"Path": "src/ui.py"})),
            {"type": "GENERIC", "content": "Made 1 replacement", "status": "DONE"},
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nStop using bare python\n</USER_REQUEST>"},
        ])
        row_btn = ta.audit_conversation(self.brain, "cancel-btn")
        self.assertFalse(row_btn.get("user_cancelled", False))
        self.assertIn("without commit-hint block", ta.format_markdown([row_btn]))

        _write(self.brain, "cancel-plan", [
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nStart milestone\n</USER_REQUEST>"},
            _planner(("edit_file", {"Path": "src/app.py"})),
            {"type": "GENERIC", "content": "Made 1 replacement", "status": "DONE"},
            {"type": "USER_INPUT", "content": "<USER_REQUEST>\nNo, cancel the plan\n</USER_REQUEST>"},
        ])
        row_cancel = ta.audit_conversation(self.brain, "cancel-plan")
        self.assertTrue(row_cancel.get("user_cancelled"))
        self.assertNotIn("without commit-hint block", ta.format_markdown([row_cancel]))
        self.assertNotIn("without commit-hint block", ta.format_markdown([{**row_cancel, "commit_check": {"checked": 0, "findings": []}}]))
        self.assertIn("without commit-hint block", ta.format_markdown([{**row_cancel, "commit_check": {"checked": 1, "findings": []}}]))

        corr_row = {**row_btn, "user_cancelled": False, "user_corrections": ["step 3: Cancel this, never mind"]}
        self.assertNotIn("without commit-hint block", ta.format_markdown([corr_row]))

    def test_filters_new_conversation_and_compact_closing_boilerplate(self) -> None:
        import transcript_proposals as tp
        text = (
            "### Continuous Learning & Introspective Options\n"
            "- **Context hygiene**: Open a **New Conversation (+)** before the next milestone\n"
            "- **Suggestion**: Start a **New Conversation** (+) or run `/compact` to free context\n"
            "- **Tip**: Run /compact after finishing this step\n"
            "- **Suggestion**: Add compact mode toggle to table view in `table_ui.py`\n"
        )
        extracted = tp.extract_proposals_from_text(text, step_idx=5)
        self.assertEqual(len(extracted), 1)
        self.assertIn("compact mode toggle", extracted[0]["text"])
        _write(self.brain, "boiler-1", [{"type": "PLANNER_RESPONSE", "content": text}])
        row = ta.audit_conversation(self.brain, "boiler-1")
        self.assertEqual(len(row["proposals"]), 1)
        self.assertIn("table_ui.py", row["proposals"][0]["text"])

    def test_interactive_hang_and_slow_task_user_correction_cues(self) -> None:
        import transcript_cues as cues_mod
        import transcript_checks as tc
        phrases = (
            "it seems stuck in interactive mode",
            "this command does not seem to be finishing",
            "this step is taking so much time",
        )
        claude_cues = cues_mod.load_cues()
        for idx, msg in enumerate(phrases):
            cid = f"hang-cue-{idx}"
            _write(self.brain, cid, [
                {"type": "USER_INPUT", "content": "<USER_REQUEST>\nContinue plan\n</USER_REQUEST>"},
                {"type": "USER_INPUT", "content": f"<USER_REQUEST>\n{msg}\n</USER_REQUEST>"},
            ])
            row = ta.audit_conversation(self.brain, cid)
            self.assertEqual(len(row["user_corrections"]), 1, msg)
            acc: dict = {"seen_first_user": True, "user_corrections": [], "workflow_redirects": []}
            tc.extract_user_correction(msg, 1, acc, claude_cues)
            self.assertEqual(len(acc["user_corrections"]), 1, f"claude cue missed: {msg}")

    def test_has_commit_hint_id_and_missing_hash_flag(self) -> None:
        import transcript_checks as tc
        for good in ("--commit deadbeef", "--commit=0123456789abcdef", "commit-hint --commit DEADBEEF"):
            self.assertTrue(tc.has_commit_hint_id(good), good)
        for bad in ("", "Suggested Commit: feat(x): y", "--commit <id>", "--commit deadbee", "--commit 0123456789abcdef0", "--commit deadbeefx"):
            self.assertFalse(tc.has_commit_hint_id(bad), bad)

        _write(self.brain, "hint-no-id", [
            _planner(("edit_file", {"Path": "src/app.py"})),
            {"type": "GENERIC", "content": "Made 1 replacement", "status": "DONE"},
            {"type": "PLANNER_RESPONSE", "content": "Suggested Commit: feat(x): ship fix"},
        ])
        row_no_id = ta.audit_conversation(self.brain, "hint-no-id")
        self.assertTrue(row_no_id["has_commit_hint"])
        self.assertFalse(row_no_id["has_commit_hint_id"])
        self.assertIn("FLAG hint-no-: commit-hint block omitted --commit <id> hash", ta.format_markdown([row_no_id]))

        _write(self.brain, "hint-with-id", [
            _planner(("edit_file", {"Path": "src/app.py"})),
            {"type": "GENERIC", "content": "Made 1 replacement", "status": "DONE"},
            {"type": "PLANNER_RESPONSE", "content": "Suggested Commit: feat(x): ship fix\ndiagnose.py commit-hint --commit deadbeef"},
        ])
        row_with_id = ta.audit_conversation(self.brain, "hint-with-id")
        self.assertTrue(row_with_id["has_commit_hint"])
        self.assertTrue(row_with_id["has_commit_hint_id"])
        self.assertNotIn("omitted --commit <id> hash", ta.format_markdown([row_with_id]))

    def test_question_terminated_complaints_counted_and_plain_questions_exempt(self) -> None:
        import transcript_checks as tc
        import transcript_cues as cues_mod
        complaints = (
            "Why didn't I get the commit hash?",
            "I'm not getting the commit hash?",
            "Did you forget to include the deliverable?",
            "I didn't see the generated deliverable?",
            "Why did the tests take so long?",
            "Why is this taking so much time?",
        )
        claude_cues = cues_mod.load_cues()
        for idx, msg in enumerate(complaints):
            cid = f"q-comp-{idx}"
            _write(self.brain, cid, [
                {"type": "USER_INPUT", "content": "<USER_REQUEST>\nContinue plan\n</USER_REQUEST>"},
                {"type": "USER_INPUT", "content": f"<USER_REQUEST>\n{msg}\n</USER_REQUEST>"},
            ])
            row = ta.audit_conversation(self.brain, cid)
            self.assertEqual(len(row["user_corrections"]), 1, msg)
            acc: dict = {"seen_first_user": True, "user_corrections": [], "workflow_redirects": []}
            tc.extract_user_correction(msg, 1, acc, claude_cues)
            self.assertEqual(len(acc["user_corrections"]), 1, f"claude cue missed: {msg}")
        for ok_q in ("Can you help me check why the build failed?", "What is wrong here?"):
            acc_ok: dict = {"seen_first_user": True, "user_corrections": [], "workflow_redirects": []}
            tc.extract_user_correction(ok_q, 1, acc_ok, claude_cues)
            self.assertEqual(acc_ok["user_corrections"], [], ok_q)

    def test_subagent_overlap_notes_include_top_filenames(self) -> None:
        _write(self.brain, "sub-ov", [_planner(
            ("read_file", {"Path": "src/alpha.py"}),
            ("read_file", {"Path": "src/beta.py"}),
            ("read_file", {"Path": "src/gamma.py"}),
        )])
        _write(self.brain, "parent-ov", [
            _planner(("invoke_subagent", {"TypeName": "research", "Model": "flash"})),
            {"type": "GENERIC", "content": '{"conversationId": "sub-ov"}', "status": "DONE"},
            {"type": "SYSTEM_MESSAGE", "content": "[Message] sender=sub-ov content=done", "status": "DONE"},
            _planner(
                ("read_file", {"Path": "src/alpha.py"}),
                ("read_file", {"Path": "src/alpha.py"}),
                ("read_file", {"Path": "src/beta.py"}),
                ("read_file", {"Path": "src/beta.py"}),
                ("read_file", {"Path": "src/gamma.py"}),
                ("edit_file", {"Path": "src/unrelated.py", "Target": "a", "Replacement": "b"}),
            ),
        ])
        row = ta.audit_conversation(self.brain, "parent-ov")
        self.assertEqual(row["subagent_overlap_reads"], 5)
        self.assertEqual(row["subagent_overlap_files"], {"alpha.py": 2, "beta.py": 2, "gamma.py": 1})
        md = ta.format_markdown([row])
        self.assertIn("5 subagent duplicate reads (0 pending + 5 unedited overlap: alpha.py (2x), beta.py (2x), gamma.py)", md)


if __name__ == "__main__":
    unittest.main()
