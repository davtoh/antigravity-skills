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
from plan_parser import parse_plan_markdown

_BACKLOG = "# Backlog\n\n| ID | Ask |\n| :-- | :-- |\n| OBS-1 | do a thing |\n"
_VERIFY = "python -m unittest discover -s tests"


class TestInitBacklog(unittest.TestCase):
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

    def test_backlog_wraps_into_one_milestone(self) -> None:
        rc, out, plan = self._run(["--backlog", "--verify", _VERIFY])
        self.assertEqual(rc, 0)
        self.assertNotIn("BACKLOG WARNING", out)
        text = plan.read_text(encoding="utf-8")
        self.assertTrue(text.startswith(_BACKLOG.rstrip("\n")))
        parsed = parse_plan_markdown(text)
        self.assertEqual(len(parsed["milestones"]), 1)
        self.assertIn(_VERIFY, parsed["verification_commands"])

    def test_backlog_is_noop_on_real_plan(self) -> None:
        real = "# P\n\n## Milestone 1: x\n- [ ] **a.py**: t\n"
        rc, _out, plan = self._run(["--backlog"], real)
        self.assertEqual(rc, 0)
        self.assertEqual(plan.read_text(encoding="utf-8"), real)


if __name__ == "__main__":
    unittest.main()
