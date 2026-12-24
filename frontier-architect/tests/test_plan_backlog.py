"""Tests for ``plan_engine.py init --backlog`` and the 0-milestone BACKLOG WARNING."""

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
from plan_backlog import wrap_backlog
from plan_milestone_verify import milestone_command
from plan_parser import parse_plan_markdown

_BACKLOG = "# Backlog\n\n| ID | Ask |\n| :-- | :-- |\n| OBS-1 | do a thing |\n"
_VERIFY = "pytest tests/"
_ITEMS = """# Backlog

Why this exists.

- a plain note

```
- [ ] not an item, it is an example
```

## Now

- [ ] **src/a.py**: Fix the first thing. More detail here.
- [ ] **src/b.py**: Fix the second thing,
wrapped onto a second line
  - [ ] nested step

  A nested paragraph.

- [x] Third thing, already done
  - plain sub-bullet

## Later

- [ ] Fourth thing
- [ ] Fifth thing
  Verifier: `pytest tests/own.py`

### Evidence

Measured twice.
"""


class _InitCase(unittest.TestCase):
    def _run(self, argv: list[str], text: str = _BACKLOG) -> tuple[int, str, Path]:
        root = Path(tempfile.mkdtemp()).resolve()
        plan = root / ".TODO" / "backlog.md"
        plan.parent.mkdir(parents=True)
        plan.write_text(text, encoding="utf-8")
        args = plan_engine.build_parser().parse_args(["init", str(plan), *argv])
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = plan_engine.cmd_init(root, args)
        return rc, buf.getvalue(), plan


class TestInitBacklog(_InitCase):
    def test_without_flag_warns_and_keeps_file(self) -> None:
        rc, out, plan = self._run([])
        self.assertEqual(rc, 0)
        self.assertIn("BACKLOG WARNING", out)
        self.assertEqual(plan.read_text(encoding="utf-8"), _BACKLOG)

    def test_backlog_requires_verifier(self) -> None:
        rc, out, plan = self._run(["--backlog"])
        self.assertEqual(rc, 1)
        self.assertIn("--verify", out)
        self.assertEqual(plan.read_text(encoding="utf-8"), _BACKLOG)

    def test_backlog_without_items_is_refused_and_keeps_file(self) -> None:
        rc, out, plan = self._run(["--backlog", "--verify", _VERIFY])
        self.assertEqual(rc, 1)
        self.assertIn("- [ ]", out)
        self.assertEqual(plan.read_text(encoding="utf-8"), _BACKLOG)

    def test_each_item_becomes_its_own_milestone(self) -> None:
        rc, out, plan = self._run(["--backlog", "--verify", _VERIFY], _ITEMS)
        self.assertEqual(rc, 0)
        self.assertNotIn("SCOPE RECOMMENDATION", out)
        text = plan.read_text(encoding="utf-8")
        milestones = parse_plan_markdown(text)["milestones"]
        self.assertEqual([m["index"] for m in milestones], [1, 2, 3, 4, 5])
        self.assertEqual(milestones[0]["title"], "Fix the first thing")
        self.assertEqual([m["is_complete"] for m in milestones], [False, False, True, False, False])
        self.assertEqual({milestone_command(text, i) for i in range(1, 5)}, {_VERIFY})
        self.assertEqual(milestone_command(text, 5), "pytest tests/own.py")
        self.assertNotIn("Work through the backlog", text)

    def test_prose_stays_above_and_nested_lines_stay_with_their_item(self) -> None:
        _rc, _out, plan = self._run(["--backlog", "--verify", _VERIFY], _ITEMS)
        text = plan.read_text(encoding="utf-8")
        prose, first = text.split("## Milestone 1:", 1)
        for kept in ("Why this exists.", "- a plain note", "- [ ] not an item, it is an example", "### Evidence", "Measured twice."):
            self.assertIn(kept, prose)
        second = first.split("## Milestone 2:", 1)[1].split("## Milestone 3:", 1)[0]
        self.assertIn("wrapped onto a second line\n  - [ ] nested step\n\n  A nested paragraph.", second)
        self.assertIn("Section: Later", first.split("## Milestone 4:", 1)[1])

    def test_every_source_line_survives(self) -> None:
        _rc, _out, plan = self._run(["--backlog", "--verify", _VERIFY], _ITEMS)
        after = plan.read_text(encoding="utf-8").replace("  - [x] plain sub-bullet", "  - plain sub-bullet").splitlines()
        self.assertEqual([ln for ln in _ITEMS.splitlines() if ln not in after], [])

    def test_advance_ticks_only_the_named_item(self) -> None:
        _rc, _out, plan = self._run(["--backlog", "--verify", _VERIFY], _ITEMS)
        root = plan.parents[1]
        with redirect_stdout(io.StringIO()):
            rc = plan_engine.main(["advance", str(plan), "--milestone", "2"], root=root)
        self.assertEqual(rc, 0)
        done = [m["index"] for m in parse_plan_markdown(plan.read_text(encoding="utf-8"))["milestones"] if m["is_complete"]]
        self.assertEqual(done, [2, 3])

    def test_crlf_backlog_is_written_back_with_lf(self) -> None:
        root = Path(tempfile.mkdtemp()).resolve()
        plan = root / "b.md"
        plan.write_bytes(_ITEMS.replace("\n", "\r\n").encode("utf-8"))
        self.assertIsNone(wrap_backlog(plan, root, _VERIFY))
        raw = plan.read_bytes()
        self.assertNotIn(b"\r", raw)
        self.assertEqual(len(parse_plan_markdown(raw.decode("utf-8"))["milestones"]), 5)

    def test_wrapping_twice_changes_nothing(self) -> None:
        _rc, _out, plan = self._run(["--backlog", "--verify", _VERIFY], _ITEMS)
        before = plan.read_bytes()
        self.assertIsNone(wrap_backlog(plan, plan.parents[1], _VERIFY))
        self.assertEqual(plan.read_bytes(), before)

    def test_long_summary_is_cut_at_a_word(self) -> None:
        text = "# B\n\n- [ ] " + "word " * 40 + "\n"
        _rc, _out, plan = self._run(["--backlog", "--verify", _VERIFY], text)
        title = parse_plan_markdown(plan.read_text(encoding="utf-8"))["milestones"][0]["title"]
        self.assertLessEqual(len(title), 73)
        self.assertTrue(title.endswith("word…"))

    def test_backlog_is_noop_on_real_plan(self) -> None:
        real = "# P\n\nTests: `pytest tests/`\n\n## Milestone 1: x\n- [ ] **a.py**: t\n"
        rc, _out, plan = self._run(["--backlog"], real)
        self.assertEqual(rc, 0)
        self.assertEqual(plan.read_text(encoding="utf-8"), real)

    def test_leading_bold_paths_stripped_before_truncating(self) -> None:
        text = (
            "# B\n\n"
            "- [ ] **dir/sub/first.py** and **other/second.py**: Strip leading bold file paths before truncating "
            "so the milestone title starts with the action verb. Extra sentence.\n"
            "- [ ] **OBS-1**: Keep non-path label.\n"
        )
        _rc, _out, plan = self._run(["--backlog", "--verify", _VERIFY], text)
        titles = [m["title"] for m in parse_plan_markdown(plan.read_text(encoding="utf-8"))["milestones"]]
        self.assertTrue(titles[0].startswith("Strip leading bold file paths"), titles[0])
        self.assertNotIn("first.py", titles[0])
        self.assertNotIn("second.py", titles[0])
        self.assertEqual(titles[1], "OBS-1: Keep non-path label")


class TestShortenedTitles(_InitCase):
    def _titles(self, *items: str) -> tuple[list[str], str]:
        text = "# B\n\n" + "".join(f"- [ ] {item}\n" for item in items)
        _rc, out, plan = self._run(["--backlog", "--verify", _VERIFY], text)
        return [m["title"] for m in parse_plan_markdown(plan.read_text(encoding="utf-8"))["milestones"]], out

    def test_long_items_are_cut_at_a_clause_boundary(self) -> None:
        """The five items of ``regress_audit_tools_and_planning6_followup_backlog``, all cut mid-phrase before."""
        titles, _out = self._titles(
            "**a/ref.md**: say that after `advance`, `commit-hint --title` replaces only the subject description and keeps `[M<i>/<n>]`, the body.",
            "**a/py.sh**, **b/py.sh**: try `./.venv/bin/python` before `$VIRTUAL_ENV`, as their `py.cmd` and the other two launchers do.",
            "**a/r.md**, **b/c.md**: document the `timeout` delta and the `test-timeout` finding (with `last running`), and state the verdict.",
            "**a/ref.md**: describe `USER SAID` for Gemini as well as Claude, and say when Gemini hook denials are counted.",
            "**a/c.md**, **b/g.md**: document `plan_engine.py advance --title`, and that the `commit:` line prints the long form.",
        )
        self.assertEqual(titles, [
            # its only boundary leaves "say that after advance", which says nothing: cut at a word instead
            "say that after advance, commit-hint --title replaces only the subject…",
            "try ./.venv/bin/python before $VIRTUAL_ENV",
            "document the timeout delta and the test-timeout finding",
            "describe USER SAID for Gemini as well as Claude",
            "document plan_engine.py advance --title",
        ])

    def test_boundary_inside_parentheses_or_after_a_label_is_not_used(self) -> None:
        titles, _out = self._titles(
            "Accept every separator the parser knows (comma, semicolon, colon and one more) in the header row",
            "**OBS-1**: " + "word " * 30,
            "Keep the report readable for people and " + "word " * 20,
        )
        self.assertEqual(titles[0], "Accept every separator the parser knows")
        self.assertTrue(titles[1].startswith("OBS-1: word") and titles[1].endswith("word…"), titles[1])
        self.assertEqual(titles[2], "Keep the report readable for people")

    def test_init_lists_only_the_shortened_titles(self) -> None:
        _titles, out = self._titles("Short one", "Keep the report readable for people, " + "word " * 20)
        self.assertIn("Milestone 2: Keep the report readable for people\n", out)
        self.assertNotIn("Milestone 1: Short one", out)
        self.assertIn("edit the heading", out)
        self.assertNotIn("edit the heading", self._titles("Short one")[1])


if __name__ == "__main__":
    unittest.main()
