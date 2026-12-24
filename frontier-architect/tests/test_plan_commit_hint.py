"""Tests for ``plan_commit_hint`` full path-token stripping and ``advance --title``."""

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
import plan_engine  # noqa: E402


class TestStripPathTokens(unittest.TestCase):
    def test_strips_full_dir_file_tokens_with_changed_files(self) -> None:
        ps = {
            "slug": "demo_plan",
            "total_milestones": 2,
            "milestones": [{"index": 1, "title": "Fix system-diagnostics/scripts/commit_hint.py parser"}],
        }
        got = plan_commit_hint.build_commit_suggestion(
            ps, 1, changed_files=["system-diagnostics/scripts/commit_hint.py"]
        )
        self.assertEqual(got, 'git commit -m "feat(demo): [M1/2] fix parser"')
        self.assertNotIn("system-diagnostics/", got)
        self.assertNotIn("scripts/", got)

    def test_strips_full_dir_file_tokens_without_changed_files(self) -> None:
        ps = {
            "slug": "demo_plan",
            "total_milestones": 2,
            "milestones": [{"index": 1, "title": "Update dir/sub/a.py and pkg/b.py guards"}],
        }
        got = plan_commit_hint.build_commit_suggestion(ps, 1)
        self.assertEqual(got, 'git commit -m "feat(demo): [M1/2] update guards"')

    def test_advance_title_override_keeps_milestone_tag_and_trailer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / ".TODO").mkdir()
            (root / "src").mkdir()
            (root / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
            (root / ".TODO" / "demo.md").write_text(
                "# Demo\n\nTests: `pytest tests/`\n\n## Milestone 1: Long original milestone title\n- [ ] Task\n",
                encoding="utf-8",
            )
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(plan_engine.main(["init", ".TODO/demo.md"], root=root), 0)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = plan_engine.main(["advance", "demo", "--milestone", "1", "--title", "Tighten check subject"], root=root)
            self.assertEqual(rc, 0)
            text = out.getvalue()
            self.assertIn("feat(demo): [M1/1] tighten check subject", text)
            self.assertIn("Plan-Milestone: demo#1", text)


if __name__ == "__main__":
    unittest.main()
