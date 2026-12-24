"""Tests for plan_drift advisories, portfolio hint/aliases and the repaired Suggested Commit text."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_commit_hint  # noqa: E402
import plan_drift  # noqa: E402
import plan_engine  # noqa: E402

PLAN = """# Plan: {name}

## Milestone 1: {title}{label}
{tasks}
"""


class TestSuggestedCommit(unittest.TestCase):
    def test_garbled_title_regression(self) -> None:
        title = "Core `spike_engine.py` & `.frontier/spikes/` Ledger *(Active)*"
        subject = plan_commit_hint.clean_subject(title, "fallback")
        self.assertEqual(subject, "core spike_engine.py .frontier/spikes Ledger")
        self.assertNotIn("enginepy", subject)

    def test_shell_unsafe_characters_become_spaces(self) -> None:
        subject = plan_commit_hint.clean_subject('Fix "quoted" $VAR; rm -rf & more', "x")
        for ch in '"$;&':
            self.assertNotIn(ch, subject)
        self.assertEqual(subject, "fix quoted VAR rm -rf more")

    def test_fallback_when_title_empty(self) -> None:
        self.assertEqual(plan_commit_hint.clean_subject("`*()*`", "complete milestone 2"), "complete milestone 2")

    def test_with_trailers_only_decorates_real_commit_hints(self) -> None:
        ps = {"slug": "s", "plan_path": ".TODO/s.md", "total_milestones": 2}
        decorated = plan_commit_hint.with_trailers('git commit -m "feat(s): x"', ps, 2)
        self.assertTrue(decorated.endswith("\nPlan-Milestone: s#2"))
        for plain in ("(Already committed as abc123)", "(None - Milestone was verification/audit only; no application code changes)"):
            self.assertEqual(plan_commit_hint.with_trailers(plain, ps, 2), plain)

    def test_suggestion_and_trailers(self) -> None:
        ps = {"slug": "formalized_spike_lifecycle_plan", "plan_path": ".TODO/p.md", "total_milestones": 3,
              "milestones": [{"index": 1, "title": "Core `a.py` & Ledger"}]}
        self.assertEqual(plan_commit_hint.build_commit_suggestion(ps, 1),
                         'git commit -m "feat(formalized-spike-lifecycle): [M1/3] core a.py Ledger"')
        trailers = plan_commit_hint.build_commit_trailers(ps, 1)
        self.assertEqual(trailers, ["Verification: not run",
                                    "Plan-Milestone: formalized_spike_lifecycle_plan#1"])

    def test_suggestion_preserves_planning_substring(self) -> None:
        ps = {"slug": "regress_audit_tools_and_planning4_backlog", "plan_path": ".TODO/p.md", "total_milestones": 3,
              "milestones": [{"index": 2, "title": "Fix discovery"}]}
        self.assertEqual(plan_commit_hint.build_commit_suggestion(ps, 2),
                         'git commit -m "feat(regress-audit-tools-and-planning4-backlog): [M2/3] fix discovery"')

    def test_message_is_commit_text_only_without_shell_wrapper_or_coauthor(self) -> None:
        ps = {"slug": "s", "plan_path": ".TODO/s.md", "total_milestones": 2}
        ps["milestones"] = [{"index": 2, "title": "Do it", "tasks": [{"text": "**a/b.py**: add `x`"}]}]
        ctx = plan_commit_hint.milestone_commit_context({"command": "python -m unittest", "exit_code": 0}, "Why it changed.")
        out = plan_commit_hint.with_trailers('git commit -m "feat(s): do it"', ps, 2, ctx)
        self.assertEqual(out, "feat(s): do it\n\nWhy it changed.\n\nVerification: python -m unittest (exit 0)\nPlan-Milestone: s#2")
        self.assertNotIn("a/b.py", out)  # task text stays in the plan
        for wrapper in ("git commit", "<<'EOF'", "Co-Authored-By"):
            self.assertNotIn(wrapper, out)
        self.assertTrue(plan_commit_hint.is_message(out))
        for note in ("(Already committed as abc)", "REFUSED (leak)", ""):
            self.assertFalse(plan_commit_hint.is_message(note))
        self.assertEqual(plan_commit_hint.render_message("docs(p): register p", "", []), "docs(p): register p")
        for bad in ("<", "Co-Authored-By", "Commit body"):
            self.assertNotIn(bad, out.replace("<<'EOF'", ""))


class TestPlanDrift(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        (self.root / ".TODO").mkdir()
        (self.root / "tools").mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write_plan(self, name: str, tasks: str, label: str = " *(Active)*") -> Path:
        path = self.root / ".TODO" / f"{name}.md"
        path.write_text(PLAN.format(name=name, title="Slice", label=label, tasks=tasks), encoding="utf-8")
        return path

    def run_cli(self, *argv: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = plan_engine.main(list(argv), root=self.root)
        return rc, buf.getvalue()

    def test_target_warning_all_partial_and_none(self) -> None:
        def parsed(tasks: str) -> dict:
            from plan_parser import parse_plan_markdown
            return parse_plan_markdown(PLAN.format(name="p", title="S", label="", tasks=tasks))["milestones"][0]

        ok = parsed("- [ ] **tools/a.py**: add")
        self.assertIsNone(plan_drift.missing_target_warning(self.root, ok))
        dot = parsed("- [ ] **.frontier/spikes/x.json**: add")
        self.assertIsNone(plan_drift.missing_target_warning(self.root, dot))
        foreign = parsed("- [ ] **dashboard/app.py**: add\n- [ ] **web/ui.js**: add")
        warn = plan_drift.missing_target_warning(self.root, foreign) or ""
        self.assertIn("all target path(s)", warn)
        mixed = parsed("- [ ] **tools/a.py**: add\n- [ ] **dashboard/app.py**: add")
        self.assertIn("1 of 2", plan_drift.missing_target_warning(self.root, mixed) or "")

    def test_next_prints_warnings_and_clean_plan_prints_none(self) -> None:
        self.write_plan("foreign_plan", "- [ ] **dashboard/app.py**: add")
        rc, out = self.run_cli("next", "foreign_plan")
        self.assertEqual(rc, 0)
        self.assertIn("TARGET REPO WARNING", out)
        self.write_plan("clean_plan", "- [ ] **tools/a.py**: add")
        _, out = self.run_cli("next", "clean_plan")
        self.assertNotIn("WARNING", out)

    def test_mixed_bullets_and_deferred_label_flagged(self) -> None:
        self.write_plan("messy_plan", "- [ ] **tools/a.py**: add\n  - prose scope note", label=" *(Deferred to Next Turn / Milestone)*")
        _, out = self.run_cli("next", "messy_plan")
        self.assertIn("PLAN FORMAT WARNING", out)
        self.assertIn("PLAN LABEL WARNING", out)

    def test_plan_doctor_lists_advisories_without_writing(self) -> None:
        plan = self.write_plan("foreign_plan", "- [ ] **dashboard/app.py**: add")
        before = plan.read_text(encoding="utf-8")
        _, out = self.run_cli("plan-doctor")
        self.assertIn("Advisories (warn-only, no auto-fix)", out)
        self.assertIn("foreign_plan: TARGET REPO WARNING", out)
        self.assertEqual(plan.read_text(encoding="utf-8"), before)

    def test_portfolio_hint_only_for_bare_status_with_several_plans(self) -> None:
        self.write_plan("one_plan", "- [ ] **tools/a.py**: add")
        _, out = self.run_cli("status")
        self.assertNotIn("this shows ONE plan", out)
        self.write_plan("two_plan", "- [ ] **tools/b.py**: add")
        _, out = self.run_cli("status")
        self.assertIn("this shows ONE plan", out)
        _, out = self.run_cli("status", "one_plan")
        self.assertNotIn("this shows ONE plan", out)

    def test_plural_aliases_route_to_portfolio_and_do_not_collide(self) -> None:
        self.write_plan("one_plan", "- [ ] **tools/a.py**: add")
        _, canonical = self.run_cli("plan-status")
        for alias in ("plans", "portfolio"):
            rc, out = self.run_cli(alias)
            self.assertEqual((rc, out), (0, canonical), alias)
        _, single = self.run_cli("status", "one_plan")
        self.assertIn("Frontier Architect Plan Status", single)
        self.assertNotIn("Plan Portfolio Status", single)


class TestPathHeuristics(unittest.TestCase):
    def _paths(self, *tokens: str) -> list[str]:
        task = " ".join(f"`{t}`" for t in tokens)
        return plan_drift.target_paths({"tasks": [{"text": task}]})

    def test_placeholders_ratios_slashpairs_and_mime_ignored(self) -> None:
        noise = ["TBD/", "TBD/path", "1/2", "3/4", "CI/CD", "UI/UX", "pass/fail", "text/html", "application/json", "and/or"]
        self.assertEqual(self._paths(*noise), [])

    def test_real_paths_survive(self) -> None:
        real = ["frontier-architect/scripts/plan_drift.py", ".claude/hooks/x.py", "scripts/", "tests/test_x.py"]
        self.assertEqual(self._paths(*real), real)

    def test_bare_active_token_stripped_from_commit_subject(self) -> None:
        self.assertEqual(plan_commit_hint.clean_subject("Edge Case Hardening Active", "x"), "edge Case Hardening")


if __name__ == "__main__":
    unittest.main()
