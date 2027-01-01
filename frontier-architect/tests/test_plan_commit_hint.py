"""Tests for ``plan_commit_hint`` full path-token stripping and ``advance --title``."""

import contextlib
import importlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_cli_output  # noqa: E402
import plan_cli_retro  # noqa: E402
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


class TestCommitHintCliResolution(unittest.TestCase):
    def test_refresh_uses_diagnose_fallback_when_not_on_path(self) -> None:
        try:
            with patch("shutil.which", return_value=None):
                reloaded = importlib.reload(plan_cli_output)
                self.assertIn("run diagnose.py commit-hint:", reloaded.REFRESH)
                self.assertIn("run diagnose.py commit-hint:", reloaded.refresh_line())
            with patch("shutil.which", return_value="/usr/local/bin/commit-hint"):
                reloaded = importlib.reload(plan_cli_output)
                self.assertIn("run commit-hint:", reloaded.REFRESH)
                self.assertNotIn("diagnose.py commit-hint", reloaded.REFRESH)
        finally:
            importlib.reload(plan_cli_output)

    def test_commit_lines_uses_commit_audience_resolution(self) -> None:
        fake_record = {"id": "abcdef123456", "changes": [("M", "a.py")]}
        fake_audience = SimpleNamespace(
            commit_line=lambda cid: f"commit: diagnose.py commit-hint --commit {cid}",
            render_agent=lambda msg, changes, cid: f"{msg}\n\nfiles: {len(changes)}\ncommit: diagnose.py commit-hint --commit {cid}",
        )
        with (
            patch.object(plan_cli_output, "store_commit", return_value=fake_record),
            patch.dict(sys.modules, {"commit_audience": fake_audience}),
        ):
            out = plan_cli_output.commit_lines(Path("."), "feat: demo", "demo")
        self.assertIn("run diagnose.py commit-hint:", out)
        self.assertIn("commit: diagnose.py commit-hint --commit abcdef123456", out)

    def test_retro_commit_reminder_uses_diagnose_fallback_when_not_on_path(self) -> None:
        entry = {
            "milestone_index": 2,
            "token_efficiency_grade": "A",
            "tool_reliability_scores": {"pytest": 5},
        }
        buf = io.StringIO()
        with patch("shutil.which", return_value=None), contextlib.redirect_stdout(buf):
            plan_cli_retro.print_retrospective_summary(entry, "demo", None)
        self.assertIn("run `diagnose.py commit-hint --commit <id>` only on yes", buf.getvalue())

        buf = io.StringIO()
        with patch("shutil.which", return_value="/usr/local/bin/commit-hint"), contextlib.redirect_stdout(buf):
            plan_cli_retro.print_retrospective_summary(entry, "demo", None)
        self.assertIn("run `commit-hint --commit <id>` only on yes", buf.getvalue())


class TestCommitContractAndRetroRefresh(unittest.TestCase):
    def test_header_requires_verbatim_commit_line(self) -> None:
        self.assertIn("files:", plan_cli_output.HEADER)
        self.assertIn("commit: <cli> --commit <id>", plan_cli_output.HEADER)
        self.assertIn("verbatim", plan_cli_output.HEADER)

    def test_retro_commit_reminder_references_refreshed_commit_line(self) -> None:
        entry = {
            "milestone_index": 1,
            "token_efficiency_grade": "A",
            "tool_reliability_scores": {"pytest": 5},
        }
        buf = io.StringIO()
        with patch("shutil.which", return_value=None), contextlib.redirect_stdout(buf):
            plan_cli_retro.print_retrospective_summary(entry, "demo", None)
        text = buf.getvalue()
        self.assertIn("refreshed", text)
        self.assertIn("commit: diagnose.py commit-hint --commit <id>", text)
        self.assertIn("verbatim", text)

    def _setup_demo_repo(self, root: Path, git_cmd: list[str], env: dict[str, str]) -> str:
        subprocess.run([*git_cmd, "init", "-q"], cwd=root, check=True, capture_output=True)
        (root / "src").mkdir()
        (root / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
        (root / ".gitignore").write_text(".frontier/\n", encoding="utf-8")
        subprocess.run([*git_cmd, "add", "-A"], cwd=root, check=True, capture_output=True)
        subprocess.run([*git_cmd, "commit", "-q", "-m", "base"], cwd=root, check=True, capture_output=True)
        (root / ".TODO").mkdir()
        (root / ".TODO" / "demo.md").write_text(
            "# Demo\n\nTests: `pytest tests/`\n\n## Milestone 1: Initial Slice\n- [ ] Task\n",
            encoding="utf-8",
        )
        with patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(plan_engine.main(["init", ".TODO/demo.md"], root=root), 0)
        (root / "src" / "app.py").write_text("x = 2\n", encoding="utf-8")
        adv_out = io.StringIO()
        with patch.dict(os.environ, env), contextlib.redirect_stdout(adv_out):
            self.assertEqual(plan_engine.main(["advance", "demo", "--milestone", "1"], root=root), 0)
        return adv_out.getvalue()

    def test_retrospective_refreshes_last_commit_and_keeps_plan_milestone(self) -> None:
        diag = SCRIPTS_DIR.parents[1] / "system-diagnostics" / "scripts"
        if not (shutil.which("git") and (diag / "commit_apply.py").is_file()):
            self.skipTest("needs git and system-diagnostics")
        id_re = re.compile(r"^commit: (?:diagnose\.py )?commit-hint --commit ([0-9a-f]{12})$", re.M)
        env = {**os.environ, "CLAUDE_CODE_SESSION_ID": "", "AGY_CONVERSATION_ID": "",
               "FRONTIER_NO_PORT_PROBE": "1", "FRONTIER_PRIVATE_TERMS": "",
               "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.test",
               "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.test"}
        git_cmd = ["git", "-c", "user.name=T", "-c", "user.email=t@example.test"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            old_id = id_re.search(self._setup_demo_repo(root, git_cmd, env)).group(1)
            retro_out = io.StringIO()
            with patch.dict(os.environ, env), contextlib.redirect_stdout(retro_out):
                self.assertEqual(plan_engine.main(
                    ["retrospective", "demo", "--milestone", "1", "--grade", "A", "--tri", "5,5,5,5",
                     "--steps", "10", "--retries", "0", "--went-well", "clean", "--went-wrong", "none", "--better", "none"],
                    root=root,
                ), 0)
            text = retro_out.getvalue()
            self.assertIn("\nfiles: ", text)
            fresh_id = id_re.search(text).group(1)
            self.assertNotEqual(fresh_id, old_id)
            stored = json.loads((root / ".frontier" / "last_commit.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["id"], fresh_id)
            self.assertIn("Plan-Milestone: demo#1", stored["message"])
            res = subprocess.run(
                [sys.executable, str(diag / "diagnose.py"), "commit-hint", "--root", str(root),
                 "--for", "agent", "--no-regress", "--commit", fresh_id],
                capture_output=True, text=True, encoding="utf-8", env=env, check=False,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            body = subprocess.run([*git_cmd, "log", "-1", "--format=%B"], cwd=root, check=True,
                                  capture_output=True, text=True, encoding="utf-8").stdout
            self.assertIn("Plan-Milestone: demo#1", body)


class TestObsResolveReminder(unittest.TestCase):
    def test_extract_and_format_obs_resolve_hints(self) -> None:
        self.assertEqual(plan_cli_output.extract_obs_ids("Fix obs-009 and OBS-002", "re: OBS-009"), ("OBS-002", "OBS-009"))
        self.assertEqual(plan_cli_output.format_obs_resolve_hints((), "demo", 1), [])
        lines = plan_cli_output.format_obs_resolve_hints(("OBS-002", "OBS-009"), "demo", 2)
        self.assertIn("OBS resolve reminder (OBS-002, OBS-009)", lines[0])
        self.assertIn('diagnose.py observations resolve OBS-002 --resolution "<summary>" --plan demo --milestone M2', lines[1])
        self.assertIn("OBS-009", lines[2])
        many = tuple(f"OBS-{i:03d}" for i in range(1, 8))
        capped = plan_cli_output.format_obs_resolve_hints(many, "demo", 1)
        self.assertEqual(len(capped), 7)
        self.assertIn("2 more", capped[-1])

    def test_advance_prints_obs_resolve_hint_for_milestone_and_note(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / ".TODO").mkdir()
            (root / ".TODO" / "demo.md").write_text(
                "# Demo\n\nTests: `pytest tests/`\n\n## Milestone 1: Fix OBS-011\n- [ ] Task\n",
                encoding="utf-8",
            )
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(plan_engine.main(["init", ".TODO/demo.md"], root=root), 0)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = plan_engine.main(["advance", "demo", "--milestone", "1", "--note", "Also covers obs-042"], root=root)
            self.assertEqual(rc, 0)
            text = out.getvalue()
            self.assertIn("OBS resolve reminder (OBS-011, OBS-042):", text)
            self.assertIn("observations resolve OBS-011", text)
            self.assertIn("observations resolve OBS-042", text)
            self.assertNotIn("OBSERVATION WARNING", text)

    def test_advance_skips_resolved_and_warned_ids_from_reminder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / ".TODO").mkdir()
            (root / ".diagnostics").mkdir()
            (root / ".diagnostics" / "observation_catalog.json").write_text(
                json.dumps({"observations": [{"id": "OBS-001", "status": "open"}, {"id": "OBS-003", "status": "resolved"}]}),
                encoding="utf-8",
            )
            (root / ".TODO" / "demo.md").write_text(
                "# Demo\n\nTests: `pytest tests/`\n\n## Milestone 1: Fix OBS-001 and OBS-003\n- [ ] Task\n",
                encoding="utf-8",
            )
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(plan_engine.main(["init", ".TODO/demo.md"], root=root), 0)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = plan_engine.main(["advance", "demo", "--milestone", "1", "--note", "Also ref OBS-099"], root=root)
            self.assertEqual(rc, 0)
            text = out.getvalue()
            summary = text.split("[plan_engine] Suggested Commit")[0]
            self.assertIn("OBSERVATION WARNING", summary)
            self.assertIn("OBS resolve reminder (OBS-099):", summary)
            self.assertNotIn("OBS-003", summary)
            self.assertNotIn("OBS resolve reminder (OBS-001", summary)


if __name__ == "__main__":
    unittest.main()
