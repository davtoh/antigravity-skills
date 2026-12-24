"""Tests for ``plan_commit_hint`` full path-token stripping and ``advance --title``."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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


class TestSubjectCase(unittest.TestCase):
    def test_only_an_ordinary_first_word_is_lowercased(self) -> None:
        cases = {
            "Try ./.venv before $VIRTUAL_ENV": "try ./.venv before VIRTUAL_ENV",
            "describe `USER SAID` for Gemini": "describe USER SAID for Gemini",
            "Re-run the Checks tier": "re-run the Checks tier",
            "A shorter title": "a shorter title",
            "USER SAID is counted": "USER SAID is counted",
            "GitHub runs are named": "GitHub runs are named",
            "README.md says so": "README.md says so",
            "Docs/Guide.md says so": "Docs/Guide.md says so",
        }
        for title, want in cases.items():
            with self.subTest(title):
                self.assertEqual(plan_commit_hint.clean_subject(title, "x"), want)


class TestAdvanceCidPlaceholder(unittest.TestCase):
    def _advance(self, session: tuple[str, str], milestone: int, total: int) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / ".TODO").mkdir()
            body = "".join(f"\n## Milestone {i}: Step {i}\n- [ ] Task\n" for i in range(1, total + 1))
            (root / ".TODO" / "demo.md").write_text(f"# Demo\n\nTests: `pytest tests/`\n{body}", encoding="utf-8")
            out = io.StringIO()
            with patch("plan_sessions.current_session", return_value=session), contextlib.redirect_stdout(out):
                self.assertEqual(plan_engine.main(["init", ".TODO/demo.md"], root=root), 0)
                self.assertEqual(plan_engine.main(["advance", "demo", "--milestone", str(milestone)], root=root), 0)
            return out.getvalue()

    def test_placeholder_only_without_a_known_session(self) -> None:
        for total in (1, 2):  # the completed and the in-progress message
            with self.subTest(total=total):
                self.assertNotIn("--cid <cid>", self._advance(("claude", "abc-123"), 1, total))
                self.assertIn("--milestone 1 --cid <cid> --tri", self._advance(("", ""), 1, total))


if __name__ == "__main__":
    unittest.main()
