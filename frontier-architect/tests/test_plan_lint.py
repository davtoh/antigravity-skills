"""Tests for the ``init`` plan lint and the ``**Approval**`` box."""

from contextlib import redirect_stdout
from pathlib import Path
import io
import sys
import tempfile
import unittest

_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import plan_engine
from plan_lint import lint_plan, uses_bare_python

_REPO = Path(__file__).resolve().parents[2]
_CLEAN = "# P\n\n## Milestone 1: A\n- [ ] **a.py**: add\n\nVerifier: `pytest tests/`\n"
_APPROVAL = _CLEAN.replace("- [ ] **a.py**", "- [ ] **Approval**: delete the old store?\n- [ ] **a.py**")


class TestLintRules(unittest.TestCase):
    def test_clean_plan_has_no_findings(self) -> None:
        self.assertEqual(lint_plan(_CLEAN), ([], []))

    def test_open_checkbox_outside_a_milestone(self) -> None:
        errors, _ = lint_plan(_CLEAN + "\n## Sign-off\n- [ ] full run\n")
        self.assertEqual(len(errors), 1)
        self.assertIn("line 9: checkbox outside any milestone", errors[0])

    def test_ticked_or_fenced_boxes_outside_are_ignored(self) -> None:
        text = "# P\n\n- [x] done before\n\n```\n- [ ] example\n```\n" + _CLEAN[4:]
        self.assertEqual(lint_plan(text), ([], []))

    def test_boxes_without_any_milestone(self) -> None:
        errors, _ = lint_plan("# B\n\n- [ ] one\n")
        self.assertIn("--backlog", errors[0])

    def test_milestone_without_verifier(self) -> None:
        errors, _ = lint_plan("# P\n\n## Milestone 1: A\n- [ ] a\n")
        self.assertIn("line 3: Milestone 1 has no runnable verifier", errors[0])

    def test_child_plan_milestone_needs_no_verifier(self) -> None:
        text = "# M\n\n## Milestone 1: A\n- [ ] build\n- **Child Plan**: `.TODO/child.md`\n"
        self.assertEqual(lint_plan(text), ([], []))

    def test_finished_milestone_is_not_linted(self) -> None:
        self.assertEqual(lint_plan("# P\n\n## Milestone 1: A\n- [x] a\n"), ([], []))

    def test_bare_python_in_verifier_names_its_line(self) -> None:
        errors, _ = lint_plan(_CLEAN.replace("pytest tests/", "python3 -m unittest"))
        self.assertIn("line 6: Milestone 1 verifier uses bare python", errors[0])

    def test_bare_python_detection(self) -> None:
        for command in ("python -m unittest", "python3.12 x.py", "cd a && python t.py", "A=1 python t.py"):
            self.assertTrue(uses_bare_python(command), command)
        for command in (".venv/bin/python -m unittest", "sh s/py.sh -m unittest", "pytest --python x", "python-x run"):
            self.assertFalse(uses_bare_python(command), command)

    def test_more_than_six_boxes_warns_without_counting_approval(self) -> None:
        six = "\n".join(f"- [ ] t{i}" for i in range(6))
        self.assertEqual(lint_plan(_APPROVAL.replace("- [ ] **a.py**: add", six)), ([], []))
        errors, warnings = lint_plan(_CLEAN.replace("- [ ] **a.py**: add", six + "\n- [ ] t6"))
        self.assertEqual(errors, [])
        self.assertIn("line 3: Milestone 1 has 7 checkboxes", warnings[0])

    def test_ask_first_without_approval_box_warns(self) -> None:
        _, warnings = lint_plan(_CLEAN.replace("add", "drop the table (ask first)"))
        self.assertIn("line 4: Milestone 1 says 'ask first'", warnings[0])
        self.assertEqual(lint_plan(_APPROVAL.replace("add", "drop it, ask first"))[1], [])
        self.assertEqual(lint_plan(_CLEAN.replace("add", 'document "ask first" items'))[1], [])

    def _order_warnings(self, order: str, done: tuple[int, ...] = ()) -> list[str]:
        body = "".join(f"## Milestone {n}: M\n- [{'x' if n in done else ' '}] a\n\nVerifier: `pytest tests/`\n\n" for n in range(1, 7))
        return lint_plan(f"# P\n\n{order}\n\n{body}")[1]

    def test_order_line_that_disagrees_with_the_numbers_warns(self) -> None:
        mixed = ("Order: Milestone 1 here, then Milestones 1 and 2 of `other_plan`, then Milestone 2 here, "
                 "then Milestone 6 (it is quick), then Milestones 3 to 5.")
        found = self._order_warnings(mixed)
        self.assertEqual(len(found), 1)
        self.assertIn("line 3: the 'Order:' line runs milestones 1, 2, 6, 3, 4, 5", found[0])
        self.assertIn("number them in the order they will run", found[0])
        for order in ("**Order:** M1, M3, M2", "Order: Milestone 2 after Milestone 4.", "- Order: M2 -> M1"):
            self.assertEqual(len(self._order_warnings(order)), 1, order)

    def test_order_line_that_agrees_is_silent(self) -> None:
        for order in ("Order: Milestones 1 and 2 run right after Milestone 1 of `other_plan`. Milestones 3 and 4 can wait.",
                      "Order: Milestone 2 after Milestone 1.", "Order: M1, M2, then M3-M6", "Order: as numbered.",
                      "```\nOrder: M2, M1\n```"):
            self.assertEqual(self._order_warnings(order), [], order)
        self.assertEqual(self._order_warnings("Order: M2, M1, M3", done=(2,)), [], "finished milestones are history")

    def test_plans_in_the_repo_have_no_errors(self) -> None:
        plans = [p for p in _REPO.glob(".TODO/*.md") if not p.name.startswith("learning_proposal")]
        if not plans:
            self.skipTest("no .TODO plans in this checkout")
        found = {p.name: errors for p in plans if (errors := lint_plan(p.read_text(encoding="utf-8"))[0])
                 and "## Milestone" in p.read_text(encoding="utf-8")}
        self.assertEqual(found, {})


class TestLintAndApprovalInEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.plan = self.root / ".TODO" / "p.md"
        self.plan.parent.mkdir(parents=True)

    def _engine(self, text: str | None, *argv: str) -> tuple[int, str]:
        if text is not None:
            self.plan.write_text(text, encoding="utf-8")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = plan_engine.main(list(argv), root=self.root)
        return rc, buf.getvalue()

    def test_init_with_errors_registers_nothing(self) -> None:
        rc, out = self._engine("# P\n\n## Milestone 1: A\n- [ ] a\n", "init", ".TODO/p.md")
        self.assertEqual(rc, 1)
        self.assertIn("PLAN ERROR: line 3", out)
        self.assertFalse((self.root / ".frontier" / "plans" / "p").exists())

    def test_refused_backlog_keeps_its_bytes(self) -> None:
        backlog = "# B\n\n- [ ] one\n"
        rc, _ = self._engine(backlog, "init", ".TODO/p.md", "--backlog", "--verify", "python -m unittest")
        self.assertEqual(rc, 1)
        self.assertEqual(self.plan.read_text(encoding="utf-8"), backlog)

    def test_init_warning_still_registers(self) -> None:
        rc, out = self._engine(_CLEAN.replace("add", "drop it, ask first"), "init", ".TODO/p.md")
        self.assertEqual(rc, 0)
        self.assertIn("PLAN WARN: line 4", out)

    def test_advance_refuses_an_unticked_approval(self) -> None:
        self.assertEqual(self._engine(_APPROVAL, "init", ".TODO/p.md")[0], 0)
        rc, out = self._engine(None, "advance", ".TODO/p.md", "--milestone", "1")
        self.assertEqual(rc, 1)
        self.assertIn("waiting for approval", out)
        self.assertIn("- [x] **Approval**", out)
        self.assertEqual(self.plan.read_text(encoding="utf-8"), _APPROVAL)

    def test_advance_passes_a_ticked_approval(self) -> None:
        ticked = _APPROVAL.replace("- [ ] **Approval**", "- [x] **Approval**")
        self.assertEqual(self._engine(ticked, "init", ".TODO/p.md")[0], 0)
        rc, out = self._engine(None, "advance", ".TODO/p.md", "--milestone", "1")
        self.assertEqual(rc, 0, out)


if __name__ == "__main__":
    unittest.main()
