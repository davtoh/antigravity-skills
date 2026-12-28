#!/usr/bin/env python3
"""`verify` tests the active milestone, and commits only claim what was recorded (retro 13sess_1216, fix A)."""

import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import plan_engine
import plan_milestone_verify as mv
import plan_parser
import plan_verify

LAUNCH = "sh frontier-architect/scripts/py.sh"
M1 = f'{LAUNCH} -m unittest discover -s a/tests -p "test_a*.py"'
M2 = f'{LAUNCH} -m unittest discover -s b/tests -p "test_b*.py"'
SPIKE = f"{LAUNCH} frontier-architect/scripts/plan_engine.py spike status"
PLAN = f"""# Two steps

## Milestone 1: First

- [ ] **a.py**: mention `python -m unittest decoy` in a task

Verifier: `{M1}`

## Milestone 2: Second

- [ ] **b.py**: do

**Verifier:** `{M2}`

## Milestone 3: Spike

- [ ] **c.py**: do

Verifier: `{SPIKE}`

## Milestone 4: Manual

- [ ] **d.md**: check by hand
"""
BARE = "# Bare\n\n## Milestone 1: Do\n\n- [ ] **x.py**: do\n"


class TestParsing(unittest.TestCase):
    def test_launcher_test_commands_are_verifiers_but_other_scripts_are_not(self) -> None:
        for good in (M1, f"{LAUNCH} -m pytest tests", f"{LAUNCH} system-diagnostics/scripts/diagnose.py ci --root . --fast"):
            self.assertTrue(plan_parser._is_valid_verifier(good), good)
        for bad in (f"{LAUNCH} scripts/arch_block.py --write", "sh deploy.sh now", SPIKE):
            self.assertFalse(plan_parser._is_valid_verifier(bad), bad)

    def test_each_milestone_gets_its_own_command(self) -> None:
        self.assertEqual([mv.milestone_command(PLAN, i) for i in (1, 2, 3)], [M1, M2, SPIKE])

    def test_milestone_without_a_command_never_borrows_another_ones(self) -> None:
        self.assertEqual(mv.milestone_command(PLAN, 4), "")

    def test_plan_wide_command_still_serves_every_milestone(self) -> None:
        text = BARE + "\n## Verification\n\n```bash\npython -m unittest discover tests\n```\n"
        self.assertEqual(mv.milestone_command(text, 1), "python -m unittest discover tests")

    def test_code_block_closing_the_plan_is_shared_but_an_earlier_one_is_not(self) -> None:
        two = "# P\n\n### Milestone 1: A\n- [ ] a\n{0}\n### Milestone 2: B\n- [ ] b\n{1}"
        block = "\n```bash\npytest shared\n```\n"
        self.assertEqual(mv.milestone_command(two.format("", block), 1), "pytest shared")
        self.assertEqual(mv.milestone_command(two.format(block, ""), 2), "")

    def test_several_commands_on_one_line_all_run(self) -> None:
        text = BARE + "\nVerifier: `pytest a` and `pytest b`\n"
        self.assertEqual(mv.milestone_command(text, 1), "pytest a; pytest b")

    def test_placeholders_and_verify_itself_are_ignored(self) -> None:
        for cmd in ("pytest <file>", "python plan_engine.py verify demo"):
            self.assertEqual(mv.milestone_command(BARE + f"\nVerifier: `{cmd}`\n", 1), "", cmd)


class EngineCase(unittest.TestCase):
    """Temporary workspace; the verifier process is replaced, so no command really runs."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / ".TODO").mkdir()
        for name, text in (("demo", PLAN), ("bare", BARE)):
            (self.root / ".TODO" / f"{name}.md").write_text(text, encoding="utf-8", newline="\n")
        self.ran: list[str] = []
        self.rc = 0
        for patcher in (mock.patch.object(plan_verify, "_stream_verifier_process", side_effect=self._fake),
                        mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "", "AGY_CONVERSATION_ID": ""})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _fake(self, cmd: str, *_a: object, **_k: object) -> tuple[int, str]:
        self.ran.append(cmd)
        return self.rc, "Ran 1 test in 0.1s\n\nOK\n"

    def pe(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = plan_engine.main(list(argv), root=self.root)
        return code, out.getvalue()


class TestVerify(EngineCase):
    def test_follows_the_active_milestone(self) -> None:
        self.assertEqual(self.pe("verify", "demo")[0], 0)
        self.pe("advance", "demo", "--milestone", "1")
        self.assertEqual(self.pe("verify", "demo")[0], 0)
        self.assertEqual(self.pe("verify", "demo", "--milestone", "1")[0], 0)
        self.assertEqual(self.ran, [plan_verify._normalize_verify_cmd(c, self.root) for c in (M1, M2, M1)])

    def test_another_plans_last_command_is_never_reused(self) -> None:
        self.pe("verify", "demo")
        code, out = self.pe("verify", "bare")
        self.assertEqual((code, self.ran), (1, [plan_verify._normalize_verify_cmd(M1, self.root)]))
        self.assertIn("--command", out)

    def test_same_milestone_reuses_its_own_recorded_command(self) -> None:
        self.pe("verify", "bare", "--command", "pytest tests/x.py")
        self.assertEqual(self.pe("verify", "bare")[0], 0)
        self.assertEqual(len(self.ran), 2)
        self.assertEqual(self.ran[0], self.ran[1])


class TestCommitText(EngineCase):
    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.object(plan_engine, "_get_working_tree_code_changes", return_value=(["a.py"], True))
        patcher.start()
        self.addCleanup(patcher.stop)

    def advance(self) -> str:
        code, out = self.pe("advance", "demo", "--milestone", "1")
        self.assertEqual(code, 0)
        return out

    def files(self) -> dict[str, str]:
        """The plan and its ledger, without timestamps: opening a plan updates those."""
        paths = [self.root / ".TODO" / "demo.md", *(self.root / ".frontier").rglob("*.json")]
        return {p.relative_to(self.root).as_posix(): re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+", "", p.read_text(encoding="utf-8")) for p in paths}

    def test_names_the_command_that_passed(self) -> None:
        self.pe("verify", "demo", "--command", "pytest tests/real.py")
        self.assertIn("\nVerification: pytest tests/real.py (exit 0)\n", self.advance())

    def test_never_verified(self) -> None:
        out = self.advance()
        self.assertIn("\nVerification: not run\n", out)
        self.assertIn("WARNING: no passing `verify`", out)

    def test_last_run_failed(self) -> None:
        self.pe("verify", "demo")
        self.rc = 3
        self.pe("verify", "demo")
        self.pe("status", "demo")  # registers the plan
        before = self.files()
        code, out = self.pe("advance", "demo", "--milestone", "1")
        self.assertEqual((code, self.files()), (1, before))
        self.assertIn("exit 3", out)
        self.assertIn("plan_engine.py verify demo --milestone 1", out)
        self.assertNotIn("Verification:", out)

    def test_failed_then_passed(self) -> None:
        self.rc = 3
        self.pe("verify", "demo")
        self.assertEqual(self.pe("advance", "demo")[0], 1)
        self.rc = 0
        self.pe("verify", "demo")
        self.assertIn(f"\nVerification: {M1} (exit 0)\n", self.advance())

    def test_another_milestones_failure_does_not_refuse(self) -> None:
        self.rc = 3
        self.pe("verify", "demo", "--milestone", "2")
        self.assertIn("\nVerification: not run\n", self.advance())


class TestNextAndRetrospective(EngineCase):
    def test_next_prints_only_this_milestones_commands(self) -> None:
        out = self.pe("next", "demo")[1]
        self.assertIn(M1, out)
        self.assertNotIn(M2, out)
        for part in ("plan_engine.py verify demo", "plan_engine.py advance demo --milestone 1 --note", "plan_engine.py retrospective demo --milestone 1", "--went-wrong"):
            self.assertIn(part, out)
        self.assertEqual(json.loads(self.pe("next", "demo", "--json")[1])["verifiers"], [M1])

    def test_steps_come_from_the_running_session(self) -> None:
        row = {"cid": "sess-1", "steps": 17, "total_failures": 0}
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "sess-1"}), \
                mock.patch("plan_digest.audit_single_cid", return_value=row):
            self.pe("retrospective", "demo", "--milestone", "1", "--went-wrong", "none")
        entry = json.loads((self.root / ".frontier/plans/demo/retrospectives.json").read_text(encoding="utf-8"))[0]
        self.assertEqual((entry["steps"], entry["cid"]), (17, "sess-1"))

    def test_explicit_retries_survive_session_lookup(self) -> None:
        row = {"cid": "sess-1", "steps": 17, "total_failures": 0}
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "sess-1"}), \
                mock.patch("plan_digest.audit_single_cid", return_value=row):
            self.pe("retrospective", "demo", "--milestone", "1", "--retries", "4", "--went-wrong", "none")
        entry = json.loads((self.root / ".frontier/plans/demo/retrospectives.json").read_text(encoding="utf-8"))[0]
        self.assertEqual((entry["steps"], entry["retries"]), (17, 4))

    def test_explicit_steps_win_over_the_session(self) -> None:
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "sess-1"}), \
                mock.patch("plan_digest.audit_single_cid") as audit:
            self.pe("retrospective", "demo", "--milestone", "1", "--steps", "9", "--retries", "0", "--went-wrong", "none")
        audit.assert_not_called()
        entry = json.loads((self.root / ".frontier/plans/demo/retrospectives.json").read_text(encoding="utf-8"))[0]
        self.assertEqual(entry["steps"], 9)


if __name__ == "__main__":
    unittest.main()
