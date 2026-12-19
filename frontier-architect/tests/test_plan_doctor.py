"""Tests for plan_doctor: dry run is read-only; each fix is idempotent and undoable."""

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_doctor as pd  # noqa: E402
import plan_engine  # noqa: E402


class _PlanDoctorBase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / ".TODO").mkdir()

    def plan(self, slug: str, text: str) -> Path:
        p = self.root / ".TODO" / f"{slug}.md"
        p.write_bytes(text.encode("utf-8"))
        return p

    def ledger(self, slug: str, status: str) -> Path:
        d = self.root / ".frontier" / "plans" / slug
        d.mkdir(parents=True)
        (d / "state.json").write_bytes(json.dumps({"slug": slug, "status": status, "plan_path": f".TODO/{slug}.md"}).encode("utf-8"))
        return d / "state.json"

    def snapshot(self) -> dict[str, bytes]:
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def run_cli(self, *argv: str) -> int:
        with contextlib.redirect_stdout(io.StringIO()):
            return plan_engine.main(["plan-doctor", "--root", str(self.root), *argv])

    def drifted_workspace(self) -> None:
        self.plan("a", "# A\n> **Status: NOT IMPLEMENTED.** old\n\n## Milestone 1: X\n- [x] t\n")
        self.ledger("a", "completed")
        self.plan("b", "# B\n**Status:** COMPLETED\n\n## Milestone 1: X\n- [x] t\n- [ ] u\n")
        self.ledger("b", "in_progress")
        self.ledger("gone", "in_progress")
        self.ledger("learning_proposal_z", "in_progress")
        self.plan("learning_proposal_z", "# Note\n")


class TestPlanDoctorDryRunAndCheck(_PlanDoctorBase):
    def test_dry_run_changes_nothing(self) -> None:
        self.drifted_workspace()
        before = self.snapshot()
        self.assertEqual(self.run_cli(), 0)
        self.assertEqual(before, self.snapshot())
        self.assertFalse((self.root / ".frontier" / "doctor_backup").exists())

    def test_check_exits_1_on_header_drift_and_changes_nothing(self) -> None:
        self.plan("c", "# C\n**Status:** COMPLETED\n\n## Milestone 1: X\n- [x] t\n")
        self.ledger("c", "in_progress")
        before = self.snapshot()
        self.assertEqual(self.run_cli("--check"), 1)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(self.run_cli("--fix", "header-sync"), 0)
        self.assertEqual(self.run_cli("--check", "header-sync"), 0)

    def test_check_ignores_other_categories(self) -> None:
        self.ledger("gone", "in_progress")  # stale-ledger drift only
        self.assertEqual(self.run_cli("--check"), 0)
        self.assertEqual(self.run_cli("--check", "stale-ledger"), 1)

    def test_dry_run_proposes_all_categories(self) -> None:
        self.drifted_workspace()
        cats = {a["fix"] for a in pd.plan_actions(self.root, pd.FIXES)}
        self.assertEqual(cats, set(pd.FIXES) - {"unreachable-sha"})  # needs git history: test_plan_sha_rewrite.py

    def test_clean_workspace_no_backup(self) -> None:
        self.plan("ok", "# OK\n\n## Milestone 1: X\n- [ ] t\n")
        self.assertEqual(self.run_cli("--fix", "all"), 0)
        self.assertFalse((self.root / ".frontier" / "doctor_backup").exists())


class TestPlanDoctorFixAndUndo(_PlanDoctorBase):
    def test_each_fix_is_idempotent(self) -> None:
        for fx in pd.FIXES:
            with self.subTest(fix=fx):
                shutil.rmtree(self.root / ".frontier", True)
                self.drifted_workspace()
                self.assertEqual(self.run_cli("--fix", fx), 0)
                after_first = self.snapshot()
                after_first = {k: v for k, v in after_first.items() if "doctor_backup" not in k}
                self.assertEqual(pd.plan_actions(self.root, (fx,)), [])
                self.run_cli("--fix", fx)
                second = {k: v for k, v in self.snapshot().items() if "doctor_backup" not in k}
                self.assertEqual(after_first, second)
                shutil.rmtree(self.root / ".frontier", True)
                for p in (self.root / ".TODO").glob("*.md"):
                    p.unlink()

    def test_fix_effects(self) -> None:
        self.drifted_workspace()
        self.run_cli("--fix", "all")
        self.assertIn("**Status:** COMPLETED", (self.root / ".TODO" / "a.md").read_text(encoding="utf-8"))
        self.assertNotIn("[ ]", (self.root / ".TODO" / "b.md").read_text(encoding="utf-8"))
        for slug in ("b", "gone", "learning_proposal_z"):
            data = json.loads((self.root / ".frontier" / "plans" / slug / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(data["status"], "completed", slug)

    def test_undo_restores_originals(self) -> None:
        self.drifted_workspace()
        before = {k: v for k, v in self.snapshot().items()}
        self.run_cli("--fix", "all")
        self.assertNotEqual(before, {k: v for k, v in self.snapshot().items() if "doctor_backup" not in k})
        self.assertEqual(self.run_cli("--undo", "latest"), 0)
        restored = {k: v for k, v in self.snapshot().items() if "doctor_backup" not in k}
        self.assertEqual(before, restored)
        self.assertEqual(self.run_cli("--undo", "latest"), 1)  # nothing left to undo

    def test_undo_skips_corrupt_manifest(self) -> None:
        self.drifted_workspace()
        self.run_cli("--fix", "all")
        bad = self.root / ".frontier" / "doctor_backup" / "99999999-corrupt"
        bad.mkdir(parents=True)
        (bad / "manifest.json").write_text("{not valid json", encoding="utf-8")
        self.assertEqual(self.run_cli("--undo", "latest"), 0)

    def test_archived_zero_milestone_completed_survives_bootstrap_and_digest(self) -> None:
        import plan_digest
        import plan_state
        arch = self.root / ".TODO" / "archive"
        arch.mkdir(parents=True)
        plan_p = arch / "legacy_done.md"
        plan_p.write_bytes(b"# Legacy Done\n**Status:** COMPLETED\n\nDone notes.\n")
        d = self.root / ".frontier" / "plans" / "legacy_done"
        d.mkdir(parents=True)
        (d / "state.json").write_bytes(json.dumps({
            "slug": "legacy_done", "status": "in_progress", "plan_path": ".TODO/archive/legacy_done.md",
        }).encode("utf-8"))
        self.assertEqual(self.run_cli("--fix", "header-sync"), 0)
        plan_state.bootstrap_plan(self.root, plan_p)
        data = json.loads((d / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "completed")
        plan_digest.build_workspace_digest(self.root)
        self.assertEqual(pd.check_drift(self.root, "header-sync"), 0)


if __name__ == "__main__":
    unittest.main()
