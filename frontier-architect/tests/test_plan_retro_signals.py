"""Tests for went-wrong capture, evidence suggestions and refutations in retrospectives."""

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

import plan_engine  # noqa: E402
import plan_retro_signals as signals  # noqa: E402

BASE = ["retrospective", "demo", "--milestone", "1", "--tri", "5,5,5,5", "--steps", "20"]


class _DemoPlan(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        (self.root / ".TODO").mkdir()
        (self.root / ".TODO" / "demo.md").write_text("# Demo\n\nTests: `pytest tests/`\n\n## Milestone 1: A\n- [ ] **a.py**: add\n", encoding="utf-8")
        self.run_cli(["init", ".TODO/demo.md"])

    def run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = plan_engine.main(argv, root=self.root)
        return code, buf.getvalue()

    def retros(self) -> list[dict]:
        return json.loads((self.root / ".frontier/plans/demo/retrospectives.json").read_text(encoding="utf-8"))

    def scaffold(self) -> str:
        return (self.root / ".frontier/plans/demo/LEARNING_SCAFFOLD.md").read_text(encoding="utf-8")


class TestTriFlag(_DemoPlan):
    def test_tri_can_be_given_more_than_once(self) -> None:
        def scores(*tri: str) -> tuple[dict, str]:
            flags = [part for value in tri for part in ("--tri", value)]
            _, out = self.run_cli(["retrospective", "demo", "--milestone", "1", "--steps", "20", "--retries", "0", *flags])
            return self.retros()[-1]["tool_reliability_scores"], out

        self.assertEqual(scores("plan_engine=5", "diagnose=4,git=3")[0], {"plan_engine": 5, "diagnose": 4, "git": 3})
        mixed, _ = scores("5,5,5,5", "diagnose=4")
        self.assertEqual((mixed["tool_reliability"], mixed["overall"], mixed["diagnose"]), (5, 5, 4))
        kept, out = scores("diagnose=4", "bad")
        self.assertEqual(kept, {"diagnose": 4})
        self.assertIn("Could not parse --tri 'bad'", out)


class TestPlanRetroSignals(_DemoPlan):
    def test_neutral_notes_never_land_in_went_well(self) -> None:
        for flag in ("--notes", "--summary", "--decisions", "--evidence"):
            self.run_cli([*BASE, "--retries", "0", flag, "neutral text"])
            entry = self.retros()[-1]
            self.assertEqual(entry["notes"], "neutral text", flag)
            self.assertNotIn("neutral text", entry["went_well"], flag)

    def test_retries_without_went_wrong_warn_and_show_as_unconfirmed(self) -> None:
        code, out = self.run_cli([*BASE, "--retries", "2"])
        self.assertEqual(code, 0)
        self.assertIn("--went-wrong omitted", out)
        self.assertEqual(self.retros()[0]["went_wrong"], [])
        self.assertIn("M1 unconfirmed, from evidence: 2 failed command(s) or retries", self.scaffold())

    def test_explicit_none_is_accepted_and_no_evidence_stays_quiet(self) -> None:
        _, out = self.run_cli([*BASE, "--retries", "2", "--went-wrong", "none", "--better", "none"])
        self.assertNotIn("--went-wrong", out)
        self.assertNotIn("went_wrong_suggested", self.retros()[0])
        _, out = self.run_cli([*BASE, "--retries", "0"])
        self.assertNotIn("--went-wrong", out)

    def test_went_wrong_keeps_its_better_approach(self) -> None:
        _, out = self.run_cli([*BASE, "--retries", "2", "--went-wrong", "Guessed the cause", "--better", "Trace the writer first"])
        line = "Guessed the cause | Better: Trace the writer first"
        self.assertEqual(self.retros()[0]["went_wrong"], [line])
        self.assertIn(f"**What went wrong, and a better approach**: {line}", out)
        self.assertIn(f"## What Went Wrong (and a better approach)\n- {line}", self.scaffold())
        _, out = self.run_cli([*BASE, "--retries", "0", "--went-wrong", "Guessed"])
        self.assertIn("no --better", out)

    def test_hypotheses_text_is_kept_next_to_the_count(self) -> None:
        _, out = self.run_cli([*BASE, "--retries", "0", "--hypotheses", "H1: cache, refuted; H2: lock"])
        entry = self.retros()[0]
        self.assertEqual(entry["hypotheses_text"], "H1: cache, refuted; H2: lock")
        self.assertGreaterEqual(entry["hypotheses_tested"], 2)
        self.assertIn("1 refuted hypothesis(es)", out)

    def test_suggestions_hold_counts_and_never_transcript_text(self) -> None:
        row = {"failures": {"test_fail": 2}, "audit_catches": 1, "hook_blocks": ["step 3: cat /Users/me/x"], "user_corrections": ["step 9: no, wrong file"]}
        self.assertEqual(signals.suggest_went_wrong({"retries": 2}, row), [
            "2 failed command(s) or retries (test_fail=2)", "1 audit failure(s)", "1 hook denial(s)", "1 user correction(s)"])

    def test_refuted_by_amends_the_entry_and_survives_a_relog(self) -> None:
        refute = ["retrospective", "demo", "--milestone", "1", "--refuted-by", "live page shows no menu"]
        code, out = self.run_cli(refute)
        self.assertEqual(code, 1)
        self.assertIn("no retrospective logged", out)
        self.run_cli([*BASE, "--retries", "0", "--cid", "sess-123456"])
        code, _ = self.run_cli([*refute, "--went-wrong", "Only mocked tests ran", "--better", "Check the live page"])
        self.assertEqual(code, 0)
        self.assertEqual(len(self.retros()), 1)
        self.assertIn("M1 refuted by: live page shows no menu", self.scaffold())
        self.assertIn("Only mocked tests ran | Better: Check the live page", self.scaffold())
        self.run_cli([*BASE, "--retries", "0", "--cid", "sess-123456"])
        self.assertEqual(self.retros()[0]["refuted_by"], ["live page shows no menu"])
        ws = json.loads((self.root / ".frontier/state.json").read_text(encoding="utf-8"))
        self.assertEqual(ws["retrospectives"][0]["refuted_by"], ["live page shows no menu"])

    def test_workspace_cid_fallback_scopes_to_root_and_marks_inferred(self) -> None:
        import os
        from unittest.mock import patch
        brain = Path(self._tmp.name).resolve() / "brain"
        for cid, path_ref in (
            ("foreign-1111", "/other/unrelated/repo/demo.md"),
            ("local-2222", f"{self.root.as_posix()}/demo.md"),
        ):
            log_dir = brain / cid / ".system_generated" / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            steps = [
                {"type": "PLANNER_RESPONSE", "tool_calls": [{"name": "read_file", "args": {"Path": path_ref}}]},
                {"type": "GENERIC", "content": "ok"},
            ]
            (log_dir / "transcript.jsonl").write_text("\n".join(json.dumps(s) for s in steps) + "\n", encoding="utf-8")
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "", "AGY_CONVERSATION_ID": ""}):
            code, out = self.run_cli([
                "retrospective", "demo", "--milestone", "1", "--tri", "5,5,5,5",
                "--brain-dir", str(brain), "--went-wrong", "none",
            ])
        self.assertEqual(code, 0)
        self.assertIn("Resolved session CID local-22 via workspace fallback", out)
        entry = self.retros()[0]
        self.assertEqual((entry["cid"], entry["steps"], entry["retries"]), ("local-2222", 2, 0))
        ledger_lines = [json.loads(ln) for ln in (self.root / ".frontier/sessions.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual((ledger_lines[-1]["session_id"], ledger_lines[-1]["inferred"]), ("local-2222", True))

    def test_unresolved_cid_emits_actionable_warning(self) -> None:
        import os
        from unittest.mock import patch
        empty_brain = Path(self._tmp.name).resolve() / "empty_brain"
        empty_brain.mkdir()
        with patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "", "AGY_CONVERSATION_ID": ""}):
            code, out = self.run_cli([
                "retrospective", "demo", "--milestone", "1", "--tri", "5,5,5,5",
                "--brain-dir", str(empty_brain), "--went-wrong", "none",
            ])
        self.assertEqual(code, 0)
        self.assertIn("Warning: --steps/--retries unresolved", out)
        self.assertIn("transcript-audit --latest 1 --workspace .", out)

    def test_repeatable_proposal_persists_and_renders_in_learn_queue(self) -> None:
        code, out = self.run_cli([
            *BASE, "--retries", "0", "--went-wrong", "none",
            "--proposal", "Add dry-run flag to `cleanup_cli.py`",
            "--proposal", "none",
            "--proposal", "Add dry-run flag to `cleanup_cli.py`",
            "--proposal", "Surface stale lock PID in `lock_util.py` warning",
        ])
        self.assertEqual(code, 0)
        entry = self.retros()[0]
        self.assertEqual(entry["proposals"], [
            "Add dry-run flag to `cleanup_cli.py`",
            "Surface stale lock PID in `lock_util.py` warning",
        ])
        self.assertIn("Proposals: Add dry-run flag to `cleanup_cli.py`", out)
        self.assertIn("- **Unadopted proposal**: Surface stale lock PID in `lock_util.py` warning", out)
        self.assertIn("## Unadopted Proposals", self.scaffold())

        code_q, _ = self.run_cli(["digest", "--all", "--write-scaffold"])
        self.assertEqual(code_q, 0)
        queue_text = (self.root / ".frontier" / "LEARN_QUEUE.md").read_text(encoding="utf-8")
        self.assertIn("## Unadopted Proposals", queue_text)
        self.assertIn("Add dry-run flag to `cleanup_cli.py`", queue_text)
        self.assertIn("Surface stale lock PID in `lock_util.py` warning", queue_text)
        self.assertLess(len(queue_text.splitlines()), 80)


if __name__ == "__main__":
    unittest.main()
