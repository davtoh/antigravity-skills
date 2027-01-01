"""Milestone SHAs after branch rewrites: flagged when unreachable, re-resolved by subject, never reused by advance."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_commit_resolve as pcr  # noqa: E402
import plan_doctor as pd  # noqa: E402
import plan_engine  # noqa: E402
from plan_reconcile import inspect_workspace_plans  # noqa: E402
from plan_status import collect_rows  # noqa: E402

HAS_GIT = shutil.which("git") is not None
PLAN = "# Demo\n\n## Milestone 1: A\n- [x] **a.py**: a\n\n## Milestone 2: B\n- [x] **b.py**: b\n"


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


class _GitRepo(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        _git(self.root, "init", "-q", "-b", "main")
        for key, val in (("user.email", "t@example.test"), ("user.name", "t"), ("commit.gpgsign", "false")):
            _git(self.root, "config", key, val)
        (self.root / ".gitignore").write_text(".frontier/\n.TODO/\n", encoding="utf-8")
        self.base = self.commit("chore: base", ".gitignore")

    def commit(self, subject: str, name: str = "f.txt") -> str:
        if name != ".gitignore":
            (self.root / name).write_text(subject, encoding="utf-8")
        _git(self.root, "add", name)
        _git(self.root, "commit", "-q", "-m", subject)
        return _git(self.root, "rev-parse", "--short", "HEAD")

    def ledger(self, shas: list[str]) -> Path:
        (self.root / ".TODO").mkdir(exist_ok=True)
        (self.root / ".TODO" / "demo.md").write_text(PLAN, encoding="utf-8")
        sp = self.root / ".frontier" / "plans" / "demo" / "state.json"
        sp.parent.mkdir(parents=True, exist_ok=True)
        ms = [{"index": i, "status": "completed", "commit_sha": s} for i, s in enumerate(shas, 1)]
        sp.write_text(json.dumps({"slug": "demo", "status": "completed", "plan_path": ".TODO/demo.md", "milestones": ms}), encoding="utf-8")
        return sp

    def drift(self) -> list[str]:
        return next(r["drift"] for r in collect_rows(self.root) if r["slug"] == "demo")

    def shas(self, sp: Path) -> list[str]:
        return [m["commit_sha"] for m in json.loads(sp.read_text(encoding="utf-8"))["milestones"]]

    def doctor(self, *argv: str) -> int:
        with contextlib.redirect_stdout(io.StringIO()):
            return plan_engine.main(["plan-doctor", "--root", str(self.root), *argv])


@unittest.skipUnless(HAS_GIT, "git not available")
class TestUnreachableSha(_GitRepo):
    def test_reachable_shas_and_pending_are_not_flagged(self) -> None:
        m1 = self.commit("feat(demo): [M1/2] a")
        self.ledger([m1, "pending:abc1234"])
        self.assertEqual(self.drift(), [])

    def test_reset_then_recommit_is_flagged_and_fixed_with_undo(self) -> None:
        old1, old2 = self.commit("feat(demo): [M1/2] a"), self.commit("feat(demo): [M2/2] b")
        _git(self.root, "reset", "-q", "--hard", self.base)
        new1, new2 = self.commit("feat(demo): [M1/2] a", "g.txt"), self.commit("feat(demo): [M2/2] b", "g.txt")
        sp = self.ledger([old1, old2])
        before = sp.read_bytes()
        self.assertIn("unreachable_sha:1,2", self.drift())
        demo = next(r for r in inspect_workspace_plans(self.root) if r["slug"] == "demo")
        self.assertIn("unreachable_sha:1,2", demo["issues"])
        self.assertEqual(self.doctor("--fix", "unreachable-sha"), 0)
        self.assertEqual(self.shas(sp), [new1, new2])
        prev = [m["previous_commit_sha"] for m in json.loads(sp.read_text(encoding="utf-8"))["milestones"]]
        self.assertEqual(prev, [old1, old2])
        self.assertEqual(self.drift(), [])
        self.assertEqual(pd.plan_actions(self.root, ("unreachable-sha",)), [])  # idempotent
        self.assertEqual(self.doctor("--undo", "latest"), 0)
        self.assertEqual(sp.read_bytes(), before)

    def test_rebase_moves_shas_and_doctor_follows(self) -> None:
        _git(self.root, "checkout", "-q", "-b", "feature")
        old1 = self.commit("feat(demo): [M1/2] a")
        _git(self.root, "checkout", "-q", "main")
        self.commit("chore: upstream", "up.txt")
        _git(self.root, "checkout", "-q", "feature")
        _git(self.root, "rebase", "-q", "main")
        new1 = _git(self.root, "rev-parse", "--short", "HEAD")
        sp = self.ledger([old1])
        self.assertIn("unreachable_sha:1", self.drift())
        self.doctor("--fix", "unreachable-sha")
        self.assertEqual(self.shas(sp), [new1])

    def test_squash_has_no_match_and_stays_flagged(self) -> None:
        old1, old2 = self.commit("feat(demo): [M1/2] a"), self.commit("feat(demo): [M2/2] b")
        _git(self.root, "reset", "-q", "--soft", self.base)
        _git(self.root, "commit", "-q", "-m", "feat: squashed work")
        sp = self.ledger([old1, old2])
        self.assertEqual(pd.plan_actions(self.root, ("unreachable-sha",)), [])
        self.doctor("--fix", "unreachable-sha")
        self.assertEqual(self.shas(sp), [old1, old2])
        self.assertIn("unreachable_sha:1,2", self.drift())

    def test_explicit_sha_waiver_clears_drift_and_keeps_original_sha(self) -> None:
        old1, old2 = self.commit("feat(demo): [M1/2] a"), self.commit("feat(demo): [M2/2] b")
        _git(self.root, "reset", "-q", "--soft", self.base)
        _git(self.root, "commit", "-q", "-m", "feat: squashed work")
        sp = self.ledger([old1, old2])
        ps = json.loads(sp.read_text(encoding="utf-8"))
        ps["milestones"][0]["sha_waived"] = "squashed in PR #9 (abc1234)"
        sp.write_text(json.dumps(ps), encoding="utf-8")
        self.assertEqual(self.drift(), ["unreachable_sha:2"])
        self.assertEqual(self.shas(sp), [old1, old2])
        ps["milestones"][1]["sha_waived"] = "squashed in PR #9 (abc1234)"
        sp.write_text(json.dumps(ps), encoding="utf-8")
        self.assertEqual(self.drift(), [])
        self.assertEqual(self.shas(sp), [old1, old2])

    def test_numbered_scope_is_not_a_legacy_step_match(self) -> None:
        m1 = self.commit("feat(step-1-demo): [M1/2] a")
        self.commit("feat(step-1-demo): [M3/3] c")
        self.assertEqual(pcr.find_by_subject(self.root, "step_1_demo", 1), m1)

    def test_no_git_flags_nothing(self) -> None:
        plain = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, plain, True)
        self.assertEqual(pcr.unreachable_milestones(plain, {"milestones": [{"index": 1, "status": "completed", "commit_sha": "deadbee"}]}), [])


class TestReusedSha(unittest.TestCase):
    def ps(self, *shas: str) -> dict:
        return {"milestones": [{"index": i, "status": "completed", "commit_sha": s} for i, s in enumerate(shas, 1)]}

    def test_same_sha_as_previous_milestone(self) -> None:
        self.assertEqual(pcr.reused_sha(self.ps("abc1234"), 2, "abc1234"), 1)
        self.assertEqual(pcr.reused_sha(self.ps("abc1234"), 2, "abc1234def"), 1)  # short vs long form

    def test_other_values_pass(self) -> None:
        self.assertIsNone(pcr.reused_sha(self.ps("abc1234"), 2, "fff9999"))
        self.assertIsNone(pcr.reused_sha(self.ps("pending:abc1234"), 2, "pending:abc1234"))
        self.assertIsNone(pcr.reused_sha(self.ps(), 1, "abc1234"))
        self.assertIsNone(pcr.reused_sha(self.ps("abc1234", "fff9999"), 3, "abc1234"))  # only the previous one counts


@unittest.skipUnless(HAS_GIT, "git not available")
class TestAdvanceRefusesReuse(_GitRepo):
    def run_cli(self, *argv: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), patch.dict(os.environ, {"FRONTIER_NO_PORT_PROBE": "1"}):
            code = plan_engine.main([*argv, "--root", str(self.root)])
        return code, buf.getvalue()

    def test_clean_tree_without_new_commit_is_refused(self) -> None:
        (self.root / ".TODO").mkdir()
        plan_p = self.root / ".TODO" / "demo.md"
        plan_p.write_text(PLAN.replace("[x]", "[ ]"), encoding="utf-8")
        self.commit("feat(demo): [M1/2] a")
        self.assertEqual(self.run_cli("advance", "demo", "--milestone", "1")[0], 0)
        before = plan_p.read_bytes()
        code, out = self.run_cli("advance", "demo", "--milestone", "2")
        self.assertEqual(code, 1)
        self.assertIn("Refused: milestone 2 has no commit of its own", out)
        self.assertEqual(plan_p.read_bytes(), before)
        state = json.loads((self.root / ".frontier" / "plans" / "demo" / "state.json").read_text(encoding="utf-8"))
        self.assertNotEqual(state["milestones"][1]["status"], "completed")
        head = self.commit("feat(demo): [M2/2] b")
        self.assertEqual(self.run_cli("advance", "demo", "--milestone", "2")[0], 0)
        state = json.loads((self.root / ".frontier" / "plans" / "demo" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["milestones"][1]["commit_sha"], head)

    def test_explicit_commit_is_a_deliberate_override(self) -> None:
        (self.root / ".TODO").mkdir()
        (self.root / ".TODO" / "demo.md").write_text(PLAN.replace("[x]", "[ ]"), encoding="utf-8")
        head = self.commit("feat(demo): [M1/2] a")
        self.run_cli("advance", "demo", "--milestone", "1")
        self.assertEqual(self.run_cli("advance", "demo", "--milestone", "2", "--commit", head)[0], 0)


if __name__ == "__main__":
    unittest.main()
