"""Tests for rebase-safe milestone sha resolution and milestone label handling on advance."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_commit_resolve as pcr  # noqa: E402
import plan_parser  # noqa: E402

HAS_GIT = shutil.which("git") is not None


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


@unittest.skipUnless(HAS_GIT, "git not available")
class TestCommitResolve(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "t@example.com")
        _git(self.root, "config", "user.name", "t")
        _git(self.root, "config", "commit.gpgsign", "false")

    def _commit(self, subject: str) -> str:
        (self.root / "f.txt").write_text(subject, encoding="utf-8")
        _git(self.root, "add", "f.txt")
        _git(self.root, "commit", "-q", "-m", subject)
        return _git(self.root, "rev-parse", "--short", "HEAD")

    def test_find_by_subject_matches_plan_and_milestone(self) -> None:
        self._commit("feat(x): [Other Plan - Milestone 3] unrelated")
        want = self._commit("feat(fa): [Formalized SPIKE Lifecycle - Milestone 3] docs")
        self.assertEqual(pcr.find_by_subject(self.root, "formalized_spike_lifecycle_plan", 3), want)
        self.assertEqual(pcr.find_by_subject(self.root, "formalized_spike_lifecycle_plan", 2), "")

    def test_refresh_resolves_bare_pending_and_stale_sha(self) -> None:
        m1 = self._commit("feat: [Demo Thing - Milestone 1] a")
        m2 = self._commit("feat: [Demo Thing - Milestone 2] b")
        ps = {"slug": "demo_thing_plan", "milestones": [
            {"index": 1, "status": "completed", "commit_sha": "deadbee"},  # rewritten away by a rebase
            {"index": 2, "status": "completed", "commit_sha": "pending"},
            {"index": 3, "status": "active", "commit_sha": ""},
        ]}
        self.assertTrue(pcr.refresh_milestone_shas(self.root, ps))
        self.assertEqual([ps["milestones"][0]["commit_sha"], ps["milestones"][1]["commit_sha"]], [m1, m2])
        self.assertFalse(pcr.refresh_milestone_shas(self.root, ps))

    def test_valid_sha_is_left_alone(self) -> None:
        sha = self._commit("feat: [Demo Thing - Milestone 1] a")
        self._commit("feat: [Demo Thing - Milestone 1] a again")
        ps = {"slug": "demo_thing", "milestones": [{"index": 1, "status": "completed", "commit_sha": sha}]}
        self.assertFalse(pcr.refresh_milestone_shas(self.root, ps))

    def test_sha_exists_requires_ancestor_of_head(self) -> None:
        self._commit("feat: base")
        _git(self.root, "checkout", "-q", "-b", "side")
        orphan = self._commit("feat: only on side branch")
        _git(self.root, "checkout", "-q", "-")
        self.assertTrue(pcr.sha_exists(self.root, _git(self.root, "rev-parse", "--short", "HEAD")))
        self.assertFalse(pcr.sha_exists(self.root, orphan))
        self.assertFalse(pcr.sha_exists(self.root, "zzzzzzz"))

    def test_slug_match_uses_word_boundaries(self) -> None:
        self._commit("feat: [Preview Thing - Milestone 1] other plan")
        self.assertEqual(pcr.find_by_subject(self.root, "view_thing_plan", 1), "")
        want = self._commit("feat: [View Thing - Milestone 1] right plan")
        self.assertEqual(pcr.find_by_subject(self.root, "view_thing_plan", 1), want)

    def test_short_message_alone_resolves_and_later_commits_do_not_win(self) -> None:
        m5 = self._commit("feat(hud-capture-backlog): [M5/8] full page first click")
        self._commit("fix(tests): keep tests off localhost")
        ps = {"slug": "hud_capture_backlog", "milestones": [{"index": 5, "status": "completed", "commit_sha": "pending:abc1234"}]}
        self.assertTrue(pcr.refresh_milestone_shas(self.root, ps))
        self.assertEqual(ps["milestones"][0]["commit_sha"], m5)
        self.assertEqual(pcr.resolve_sha(self.root, "hud_capture_backlog", 5), m5)

    def test_mentioning_a_milestone_is_not_finishing_it(self) -> None:
        self._commit("fix(TODO): [hud_capture_backlog] re-lay out and back-fill M1-M4")
        self._commit("feat(hud-capture-backlog): [M10/12] other")
        self._commit("feat(hud-capture-backlog-two): [M1/8] other plan")
        self.assertEqual(pcr.resolve_sha(self.root, "hud_capture_backlog", 1), "unresolved")

    def test_subject_beats_an_early_trailer(self) -> None:
        done = self._commit("feat(demo): [M1/2] done")
        self._commit("docs(TODO): [demo_plan] edit plan\n\nPlan-Milestone: demo_plan#1")
        self.assertEqual(pcr.resolve_sha(self.root, "demo_plan", 1), done)

    def test_step_and_phase_subjects_match(self) -> None:
        step = self._commit("feat: [Demo Thing - Step 2] x")
        phase = self._commit("feat: [Demo Thing - Phase 3] y")
        self.assertEqual(pcr.find_by_subject(self.root, "demo_thing_plan", 2), step)
        self.assertEqual(pcr.find_by_subject(self.root, "demo_thing_plan", 3), phase)

    def test_dirty_tree_keeps_pending_marker_but_fixes_stale_sha(self) -> None:
        self._commit("feat: [Demo Thing - Milestone 1] a")
        ps = {"slug": "demo_thing_plan", "milestones": [
            {"index": 1, "status": "completed", "commit_sha": "pending:abc1234"},
        ]}
        self.assertFalse(pcr.refresh_milestone_shas(self.root, ps, dirty=True))
        self.assertEqual(ps["milestones"][0]["commit_sha"], "pending:abc1234")
        self.assertTrue(pcr.refresh_milestone_shas(self.root, ps, dirty=False))
        self.assertFalse(ps["milestones"][0]["commit_sha"].startswith("pending"))


class TestMilestoneLabels(unittest.TestCase):
    def test_advance_strips_active_and_activates_next(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d).resolve() / "plan.md"
            p.write_text(
                "## Milestone 1: Core Ledger *(Active)*\n- [ ] **a.py**: x\n\n"
                "## Milestone 2: Docs *(Deferred to Next Turn / Milestone)*\n- [ ] **b.py**: y\n",
                encoding="utf-8",
            )
            plan_parser.patch_milestone_checkboxes(p, 1)
            text = p.read_text(encoding="utf-8")
            self.assertIn("## Milestone 1: Core Ledger\n", text)
            self.assertIn("## Milestone 2: Docs *(Active)*\n", text)
            self.assertIn("- [x] **a.py**", text)

    def test_deferred_milestone_label_variants_and_completed_next_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d).resolve() / "plan.md"
            p.write_text(
                "## Milestone 1: A *(Active)*\n- [ ] **a.py**: x\n\n"
                "## Milestone 2: B *(Deferred to Next Milestone)*\n- [ ] **b.py**: y\n",
                encoding="utf-8",
            )
            plan_parser.patch_milestone_checkboxes(p, 1)
            self.assertIn("## Milestone 2: B *(Active)*\n", p.read_text(encoding="utf-8"))
            p.write_text(
                "## Milestone 1: A *(Active)*\n- [ ] **a.py**: x\n\n"
                "## Milestone 2: B *(Deferred to Next Turn)*\n- [x] **b.py**: y\n",
                encoding="utf-8",
            )
            plan_parser.patch_milestone_checkboxes(p, 1)
            self.assertNotIn("*(Active)*", p.read_text(encoding="utf-8"))

    def test_plain_title_ending_in_active_is_kept(self) -> None:
        self.assertEqual(plan_parser.STATUS_TAG_REGEX.sub("", "## Milestone 1: Go Active"), "## Milestone 1: Go Active")


if __name__ == "__main__":
    unittest.main()
