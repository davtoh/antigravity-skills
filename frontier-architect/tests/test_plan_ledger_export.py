"""Tests for plan_ledger_export and the _global export: determinism, stripped fields, no-op rewrite, malformed input, discover skip."""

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

import plan_ledger_export as le  # noqa: E402
import plan_shared_results as sr  # noqa: E402
import plan_status  # noqa: E402

STATE = {
    "slug": "p", "title": "P", "plan_path": ".TODO/p.md", "status": "completed", "updated_at": "2026-01-01T00:00:00+00:00",
    "milestones": [{"index": 1, "title": "A", "total_tasks": 2, "completed_tasks": 2, "status": "completed", "commit_sha": "abc1234"}],
    "parent_plan": {"slug": "m", "milestone": 1, "plan_path": "/abs/m.md"},
}
RETRO = [{"milestone_index": 1, "timestamp": "2026-01-01T00:00:00+00:00", "cid": "x-1", "went_well": ["ok"],
          "learn_candidates": ["lesson", "pending:abc", "/Users/me/x"], "tool_gaps": [], "skill_learn_candidates": []}]


class _LedgerExportBase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        pdir = self.root / ".frontier" / "plans" / "p"
        pdir.mkdir(parents=True)
        (pdir / "state.json").write_text(json.dumps(STATE), encoding="utf-8")
        (pdir / "retrospectives.json").write_text(json.dumps(RETRO), encoding="utf-8")
        self.out = self.root / ".TODO" / "ledger" / "p.json"


class LedgerExportTests(_LedgerExportBase):
    def test_export_strips_volatile_fields(self) -> None:
        self.assertTrue(le.export_plan(self.root, "p"))
        text = self.out.read_text(encoding="utf-8")
        for bad in ("2026-01-01", "abc1234", "pending:", "/Users/me", "x-1", "/abs/m.md"):
            self.assertNotIn(bad, text)
        doc = json.loads(text)
        self.assertEqual(doc["retrospectives"]["p#1"]["went_well"], ["ok"])
        self.assertEqual(doc["retrospectives"]["p#1"]["learn_candidates"], ["lesson"])
        self.assertEqual(doc["parent"], {"slug": "m", "milestone": 1})
        self.assertEqual(set(doc), {"schema", "slug", "parent", "retrospectives"})

    def test_strip_keeps_prose_and_masks_private_text(self) -> None:
        sid = "1894a8cb-ded2-4289-a995-cea62df23440"
        got = le.strip({"cids": [sid], "findings": ["pending-commit-sha", "/learn the rule"],
                        "notes": f"see /Users/jane/x.py, C:\\Users\\jane\\y and {sid} (1894a8cb) by jane@example.com"})
        self.assertEqual(got["findings"], ["pending-commit-sha", "/learn the rule"])
        self.assertEqual(got["notes"], "see <home>/x.py, <home>\\y and <session> (<session>) by <email>")
        self.assertNotIn("cids", got)

    def test_nothing_to_share_writes_no_file_and_drops_an_old_one(self) -> None:
        pdir = self.root / ".frontier" / "plans" / "p"
        (pdir / "state.json").write_text(json.dumps({**STATE, "parent_plan": None}), encoding="utf-8")
        (pdir / "retrospectives.json").write_text("[]", encoding="utf-8")
        self.assertFalse(le.export_plan(self.root, "p"))
        self.assertFalse(self.out.exists())
        self.out.parent.mkdir(parents=True)
        self.out.write_text(json.dumps({"schema": 1, "slug": "p", "milestones": {}, "retrospectives": {}}), encoding="utf-8")
        self.assertIn("p.json: adds nothing to its plan", le.stale_exports(self.root))
        self.assertTrue(le.export_plan(self.root, "p"))
        self.assertFalse(self.out.exists())

    def test_export_keeps_retros_from_another_machine(self) -> None:
        self.out.parent.mkdir(parents=True)
        self.out.write_text(json.dumps({"schema": 2, "slug": "p", "retrospectives": {"p#2": {"went_well": ["theirs"]}}}), encoding="utf-8")
        le.export_plan(self.root, "p")
        self.assertEqual(set(json.loads(self.out.read_text(encoding="utf-8"))["retrospectives"]), {"p#1", "p#2"})

    def test_merge_markers_are_never_overwritten(self) -> None:
        self.out.parent.mkdir(parents=True)
        self.out.write_text("<<<<<<< HEAD\n{}\n", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(le.export_plan(self.root, "p"))
            self.assertIn("p.json: malformed", le.stale_exports(self.root))
        self.assertIn("<<<<<<<", self.out.read_text(encoding="utf-8"))

    def test_two_local_retros_for_one_milestone_keep_every_lesson(self) -> None:
        rows = [{"milestone_index": 1, "learn_candidates": ["a"], "retries": 1}, {"milestone_index": 1, "learn_candidates": ["b"], "retries": 0}]
        (self.root / ".frontier" / "plans" / "p" / "retrospectives.json").write_text(json.dumps(rows), encoding="utf-8")
        got = le.build_plan_doc(self.root, "p")["retrospectives"]["p#1"]
        self.assertEqual((got["learn_candidates"], got["retries"]), (["a", "b"], 0))


class ClosedGapMergeTests(_LedgerExportBase):
    """A ``[fixed]`` mark wins over an open copy of the same gap; nothing else in the merge changes."""

    OPEN, FIXED = "The viewer drops a line", "[fixed] The viewer drops a line (abc1234)"

    def sides(self, local: dict, shared: dict) -> None:
        rows = [{"milestone_index": 1, **local}]
        (self.root / ".frontier" / "plans" / "p" / "retrospectives.json").write_text(json.dumps(rows), encoding="utf-8")
        self.out.parent.mkdir(parents=True, exist_ok=True)
        retros = {"p#1": {"milestone_index": 1, **shared}}
        doc = {"schema": 2, "slug": "p", "parent": {"slug": "m", "milestone": 1}, "retrospectives": retros}
        self.out.write_text(le.render(doc), encoding="utf-8", newline="\n")

    def test_a_mark_from_either_side_survives_the_export(self) -> None:
        for mine, theirs in ((self.OPEN, self.FIXED), (self.FIXED, self.OPEN)):
            self.sides({"tool_gaps": [mine, "Other"], "retries": 0}, {"tool_gaps": [theirs], "retries": 3})
            le.export_plan(self.root, "p")
            got = json.loads(self.out.read_text(encoding="utf-8"))["retrospectives"]["p#1"]
            self.assertEqual(got["tool_gaps"], [self.FIXED, "Other"])
            self.assertEqual(got["retries"], 0, "the local copy still wins for everything else")

    def test_stale_says_the_export_is_behind(self) -> None:
        self.sides({"tool_gaps": [self.FIXED]}, {"tool_gaps": [self.OPEN]})
        (msg,) = le.stale_exports(self.root)
        self.assertIn("p.json: the export is behind", msg)
        self.assertIn("plan_ledger_export.py --write", msg)
        le.refresh_all(self.root)
        self.assertEqual(le.stale_exports(self.root), [])

    def test_stale_says_the_local_ledger_is_behind(self) -> None:
        self.sides({"tool_gaps": [self.OPEN]}, {"tool_gaps": [self.FIXED]})
        (msg,) = le.stale_exports(self.root)
        self.assertIn("p.json: the local ledger is behind", msg)
        self.assertIn("--close-gap 'The viewer drops a line' --commit abc1234", msg)

    def test_stale_does_not_guess_when_each_side_has_something(self) -> None:
        self.sides({"went_well": ["mine"]}, {"went_well": ["theirs"]})
        (msg,) = le.stale_exports(self.root)
        self.assertIn("p.json: the two sides differ", msg)
        self.assertIn("git log -p -- .TODO/ledger/p.json", msg)


class LedgerGlobalAndIntegrationTests(_LedgerExportBase):
    def test_deterministic_and_noop_when_unchanged(self) -> None:
        le.export_plan(self.root, "p")
        first = self.out.read_bytes()
        mtime = self.out.stat().st_mtime_ns
        self.assertFalse(le.export_plan(self.root, "p"))
        self.assertEqual(self.out.read_bytes(), first)
        self.assertEqual(self.out.stat().st_mtime_ns, mtime)
        self.assertTrue(first.endswith(b"\n") and b"\r" not in first)

    def test_malformed_input_warns_and_skips(self) -> None:
        (self.root / ".frontier" / "plans" / "p" / "retrospectives.json").write_text("{bad", encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertTrue(le.export_plan(self.root, "p"))
        self.assertIn("malformed", err.getvalue())
        (self.root / ".frontier" / "plans" / "p" / "state.json").write_text("{bad", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(le.export_plan(self.root, "p"))
        self.assertFalse(le.export_plan(self.root, "missing"))

    def test_global_export_spikes_without_folded_learn(self) -> None:
        (self.root / ".TODO").mkdir(exist_ok=True)
        self.assertFalse(sr.export_global(self.root))
        sd = self.root / ".frontier" / "spikes" / "s"
        sd.mkdir(parents=True)
        (sd / "state.json").write_text(json.dumps({"slug": "s", "verdict": "pass", "closed": "2026-01-01"}), encoding="utf-8")
        self.assertTrue(sr.export_global(self.root))
        doc = json.loads((self.root / ".TODO" / "ledger" / "_global.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["spikes"], [{"slug": "s", "verdict": "pass"}])
        self.assertNotIn("folded_learn", doc)

    def test_global_export_refreshes_old_file_without_spikes(self) -> None:
        out = self.root / ".TODO" / "ledger" / "_global.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"schema": 1, "spikes": [], "folded_learn": "old"}), encoding="utf-8")
        self.assertTrue(sr.export_global(self.root))
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")), {"schema": 2, "spikes": [], "retro_history": [], "retro_issues": {}})

    def test_plan_status_ignores_ledger_dir(self) -> None:
        (self.root / ".TODO").mkdir(exist_ok=True)
        (self.root / ".TODO" / "p.md").write_text("# P\n\nTests: `pytest tests/`\n\n## Milestone 1: A\n- [x] a\n", encoding="utf-8")
        le.export_plan(self.root, "p")
        (self.root / ".TODO" / "ledger" / "stray.md").write_text("# stray\n", encoding="utf-8")
        slugs = [r["slug"] for r in plan_status.collect_rows(self.root)]
        self.assertEqual(slugs, ["p"])

    def test_init_without_results_writes_no_ledger(self) -> None:
        import plan_engine  # noqa: E402
        (self.root / ".TODO").mkdir(exist_ok=True)
        plan = self.root / ".TODO" / "b.md"
        plan.write_text("# Backlog\n\n- [ ] fix thing\n", encoding="utf-8")
        rc = plan_engine.main(["init", ".TODO/b.md", "--backlog", "--verify", "pytest tests/"], root=self.root)
        self.assertEqual(rc, 0)
        self.assertFalse((self.root / ".TODO" / "ledger" / "b.json").exists())

    def _plan(self, slug: str, parent: str | None) -> None:
        (self.root / ".TODO").mkdir(exist_ok=True)
        (self.root / ".TODO" / f"{slug}.md").write_text("# P\n\n## Milestone 1: A\n- [x] a\n", encoding="utf-8")
        pdir = self.root / ".frontier" / "plans" / slug
        pdir.mkdir(parents=True, exist_ok=True)
        state = {**STATE, "slug": slug, "parent_plan": {"slug": parent, "milestone": 1} if parent else None}
        (pdir / "state.json").write_text(json.dumps(state), encoding="utf-8")
        (pdir / "retrospectives.json").write_text(json.dumps(RETRO), encoding="utf-8")

    def test_a_child_plan_exports_its_parents_too(self) -> None:
        from types import SimpleNamespace
        import plan_cli_helpers  # noqa: E402
        for slug, parent in (("p", "m"), ("m", "top"), ("top", "p"), ("other", None)):  # the loop must end
            self._plan(slug, parent)
        plan_cli_helpers.export_after_command(self.root, SimpleNamespace(subcommand="retrospective", plan="p"))
        self.assertEqual(sorted(f.stem for f in self.out.parent.glob("*.json")), ["m", "p", "top"])

    def test_plan_doctor_fix_undo_and_reconcile_apply_refresh_ledger(self) -> None:
        from types import SimpleNamespace
        from unittest import mock
        import plan_cli_helpers  # noqa: E402
        import plan_engine  # noqa: E402
        (self.root / ".TODO").mkdir(exist_ok=True)
        (self.root / ".TODO" / "p.md").write_text("# P\n\nTests: `pytest tests/`\n\n## Milestone 1: A\n- [x] a\n", encoding="utf-8")
        with mock.patch.object(le, "refresh_all") as mock_refresh, contextlib.redirect_stdout(io.StringIO()):
            plan_engine.main(["plan-doctor"], root=self.root)
            plan_engine.main(["plan-doctor", "--check", "header-sync"], root=self.root)
            plan_engine.main(["reconcile"], root=self.root)
            mock_refresh.assert_not_called()
            self.assertEqual(plan_engine.main(["plan-doctor", "--fix", "header-sync"], root=self.root), 0)
            mock_refresh.assert_called_once_with(self.root)
            mock_refresh.reset_mock()
            plan_cli_helpers.export_after_command(self.root, SimpleNamespace(subcommand="plan-doctor", undo="latest", fix=None, check=None))
            mock_refresh.assert_called_once_with(self.root)
            mock_refresh.reset_mock()
            self.assertEqual(plan_engine.main(["reconcile", "--apply"], root=self.root), 0)
            mock_refresh.assert_called_once_with(self.root)


if __name__ == "__main__":
    unittest.main()
