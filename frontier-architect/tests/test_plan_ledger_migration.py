"""Migration survival: a clone without ``.frontier/`` gets the same milestones, retros, SPIKE verdicts and issue counts."""

import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_ledger_export as le  # noqa: E402
import plan_shared_results as sr  # noqa: E402
import retro_history as rh  # noqa: E402
import retro_issues as ri  # noqa: E402
import spike_engine  # noqa: E402

PLAN_MD = "# P\n\n## Milestone 1: A\n\n- [x] **a.py**: x\n\n## Milestone 2: B\n\n- [ ] **b.py**: y\n\n## Outcome\n\nhand written\n"
STATE = {"slug": "p", "title": "P", "plan_path": ".TODO/p.md", "status": "in_progress", "active_milestone_index": 2, "total_milestones": 2,
         "milestones": [{"index": 1, "title": "A", "total_tasks": 1, "completed_tasks": 1, "status": "completed", "commit_sha": "abc1234"},
                        {"index": 2, "title": "B", "total_tasks": 1, "completed_tasks": 0, "status": "active", "commit_sha": ""}]}
SID = "1894a8cb-ded2-4289-a995-cea62df23440"
SPIKE = {"slug": "s", "status": "closed", "verdict": "pass", "created": "2026-12-01T00:00:00+00:00", "closed": "2026-12-02T00:00:00+00:00",
         "sra": "a", "metric": "m", "pass_threshold": "1", "fail_threshold": "0", "fixture": "f", "decision_rule": "d", "timebox_days": 1,
         "scratch": ".frontier/scratch/s/", "promoted_plan": None, "measured": "9 of 10", "evidence": ".frontier/scratch/s/out.json"}
RETRO = [{"milestone_index": 1, "cid": SID, "notes": f"from /Users/jane/repo in {SID[:8]}, ask jane@example.com", "went_well": ["ok"], "learn_candidates": ["lesson"], "tool_gaps": ["gap"],
          "skill_learn_candidates": [], "token_efficiency_grade": "A", "retries": 0}]


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, capture_output=True, text=True, check=True)


class MigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, base, True)
        self.src, self.dst = base / "src", base / "clone"
        (self.src / ".TODO").mkdir(parents=True)
        (self.src / ".TODO" / "p.md").write_text(PLAN_MD, encoding="utf-8")
        pdir = self.src / ".frontier" / "plans" / "p"
        pdir.mkdir(parents=True)
        (pdir / "state.json").write_text(json.dumps(STATE), encoding="utf-8")
        (pdir / "retrospectives.json").write_text(json.dumps(RETRO), encoding="utf-8")
        spike_engine.save_state(self.src, SPIKE)
        for day, tags in (("2026-12-01", ["slow"]), ("2026-12-02", ["slow", "leak"])):
            entry = {"date": day, "scope": f"r{day[-1]}", "cids": [SID], "findings": tags, "notes": f"session {SID}"}
            rh.record_entry(self.src, entry)
            ri.sync_from_record(self.src, entry)
        le.export_plan(self.src, "p")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            sr.export_global(self.src)
        self.export_warnings = err.getvalue()
        git(self.src, "init", "-q")
        git(self.src, "add", ".TODO")
        git(self.src, "commit", "-qm", "feat(p): [M1/2] first")
        git(base, "clone", "-q", str(self.src), str(self.dst))

    def test_clone_without_frontier_hydrates_same_state(self) -> None:
        self.assertFalse((self.dst / ".frontier").exists())
        engine = SCRIPTS_DIR / "plan_engine.py"
        res = subprocess.run([sys.executable, str(engine), "status", "p"], cwd=self.dst, capture_output=True, text=True)
        self.assertIn("Milestone 2", res.stdout, res.stdout + res.stderr)
        state = json.loads((self.dst / ".frontier" / "plans" / "p" / "state.json").read_text(encoding="utf-8"))
        self.assertEqual([(m["index"], m["title"], m["status"]) for m in state["milestones"]], [(m["index"], m["title"], m["status"]) for m in STATE["milestones"]])
        retros = json.loads((self.dst / ".frontier" / "plans" / "p" / "retrospectives.json").read_text(encoding="utf-8"))
        self.assertEqual(retros, [le.strip(r) for r in RETRO])
        self.assertEqual([(s["slug"], s["verdict"], s["measured"]) for s in spike_engine.load_all(self.dst)], [("s", "pass", "9 of 10")])
        self.assertTrue((self.dst / ".frontier" / "spikes" / "s" / "SPIKE_VERDICT.md").is_file())
        self.assertEqual(rh.compute_trend(rh.load_entries(self.dst)), rh.compute_trend(rh.load_entries(self.src)))
        self.assertEqual(ri.load_issues(self.dst)["issues"], ri.load_issues(self.src)["issues"])
        self.assertEqual(le.stale_exports(self.dst), [])
        self.assertEqual(sr.restore_shared(self.dst), [])

    def test_exports_hold_no_home_path_session_id_or_email(self) -> None:
        for path in (self.src / ".TODO" / "ledger").glob("*.json"):
            self.assertIsNone(re.search(r"/Users/|/home/|1894a8cb|\w@\w", path.read_text(encoding="utf-8")), path.name)

    def test_scratch_only_evidence_warns(self) -> None:
        self.assertIn("SPIKE 's': evidence is only a .frontier/scratch path", self.export_warnings)
        self.assertFalse(sr.only_local_evidence({"evidence": ".frontier/scratch/s/out.json; headless Chrome only, live app not measured"}))

    def test_two_machines_converge_and_keep_both_sides(self) -> None:
        sr.restore_shared(self.dst)
        for root, day, tags in ((self.src, "2026-12-03", ["slow"]), (self.dst, "2026-12-04", ["drift"])):
            entry = {"date": day, "scope": f"r{day[-1]}", "findings": tags}
            rh.record_entry(root, entry)
            ri.sync_from_record(root, entry)
        shared = [r / sr.GLOBAL_REL for r in (self.src, self.dst)]
        with contextlib.redirect_stderr(io.StringIO()):
            sr.export_global(self.src)
            shared[1].write_bytes(shared[0].read_bytes())  # pull
            sr.restore_shared(self.dst)
            sr.export_global(self.dst)
            shared[0].write_bytes(shared[1].read_bytes())
            sr.restore_shared(self.src)
        self.assertEqual([e["scope"] for e in rh.load_entries(self.src)], ["r1", "r2", "r3", "r4"])
        for root in (self.src, self.dst):
            self.assertEqual(sr.stale_global(root), [])
            issues = ri.load_issues(root)["issues"]
            self.assertEqual((issues["slow"]["occurrences"], issues["slow"]["clean_streak"], issues["slow"]["status"]), (3, 1, "open"))
            self.assertEqual(issues["drift"]["occurrences"], 1)

    def test_manual_close_on_one_machine_is_shared(self) -> None:
        sr.restore_shared(self.dst)
        ri.close_issue(self.src, "leak", note="fixed", force=True)
        sr.export_global(self.src)
        (self.dst / sr.GLOBAL_REL).write_bytes((self.src / sr.GLOBAL_REL).read_bytes())
        sr.restore_shared(self.dst)
        self.assertEqual(ri.load_issues(self.dst)["issues"]["leak"]["status"], "closed")

    def test_retro_history_command_exports(self) -> None:
        cmd = [sys.executable, str(SCRIPTS_DIR / "plan_engine.py"), "retro-history", "record", "--date", "2026-12-05", "--scope", "cli", "--cids", SID, "--findings", "new-tag"]
        subprocess.run(cmd, cwd=self.dst, capture_output=True, text=True, check=True)
        doc = json.loads((self.dst / sr.GLOBAL_REL).read_text(encoding="utf-8"))
        self.assertEqual([e["scope"] for e in doc["retro_history"]], ["r1", "r2", "cli"])
        self.assertIn("new-tag", doc["retro_issues"])

    def test_outcome_render_and_staleness(self) -> None:
        doc = json.loads((self.src / ".TODO" / "ledger" / "p.json").read_text(encoding="utf-8"))
        plan = self.src / ".TODO" / "p.md"
        self.assertTrue(le.apply_outcome(plan, doc))
        self.assertFalse(le.apply_outcome(plan, doc))
        self.assertEqual(le.stale_exports(self.src), [])
        plan.write_text(plan.read_text(encoding="utf-8").replace("1/2 milestones", "0/2 milestones"), encoding="utf-8")
        self.assertTrue(any("Outcome stale" in s for s in le.stale_exports(self.src)))

    def test_backfill_from_subjects(self) -> None:
        got = le.backfill_from_git(self.src, 8)
        self.assertEqual(got, {"p#1": {"title": "A", "status": "completed", "source": "git-subject"}})


if __name__ == "__main__":
    unittest.main()
