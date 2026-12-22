#!/usr/bin/env python3
"""CLI subcommand tests for the Unified Changelog Engine (add, show, status, pr-description, commit-hint echo)."""

import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import changelog_manager


class TestCliSubcommands(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = Path(self.tmp).resolve()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_add_subcommand_with_commit_hint(self):
        parser = changelog_manager.argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="subcommand")
        changelog_manager.register_parser(sub)

        args = parser.parse_args([
            "changelog", "add",
            "--path", str(self.root),
            "--type", "refactor",
            "--title", "Stream Worker Decomposition",
            "--summary", "Split 800L module into 4 SRP services",
            "--files", "worker.py", "service.py",
            "--verify", "pytest (45 passed)",
        ])

        with patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
            ret = changelog_manager.cmd_changelog(args)
            output = mock_stdout.getvalue()

        self.assertEqual(ret, 0)
        self.assertIn("Added entry to CHANGELOG.md", output)
        self.assertIn("commit-hint --title", output)
        self.assertIn('commit-hint --title "Stream Worker Decomposition" --why "Split 800L module into 4 SRP services"', output)
        self.assertNotIn("git commit", output)

    def test_add_subcommand_git_notice_when_uninitialized(self):
        parser = changelog_manager.argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="subcommand")
        changelog_manager.register_parser(sub)

        args = parser.parse_args([
            "changelog", "add",
            "--path", str(self.root),
            "--title", "Initial Setup",
        ])

        with patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
            ret = changelog_manager.cmd_changelog(args)
            output = mock_stdout.getvalue()

        self.assertEqual(ret, 0)
        self.assertIn("# Notice: Git uninitialized. Run 'git init' first", output)
        self.assertIn("git init", output)

        tgt = self.root / "CHANGELOG.md"
        self.assertTrue(tgt.exists())
        self.assertIn("Initial Setup", tgt.read_text(encoding="utf-8"))

    def test_show_and_status_json(self):
        # Create a sample changelog
        tgt = self.root / "CHANGELOG.md"
        tgt.write_text("# Changelog\n\n## [2026-11-05] feat: Initial\n- **Summary**: Started project\n", encoding="utf-8")

        parser = changelog_manager.argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="subcommand")
        changelog_manager.register_parser(sub)

        # Show JSON
        args_show = parser.parse_args(["changelog", "show", "--path", str(self.root), "--json"])
        with patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
            ret = changelog_manager.cmd_changelog(args_show)
            data = json.loads(mock_stdout.getvalue())
        self.assertEqual(ret, 0)
        self.assertEqual(len(data), 1)
        self.assertIn("Initial", data[0]["header"])

        # Status JSON
        args_status = parser.parse_args(["changelog", "status", "--path", str(self.root), "--json"])
        with patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
            ret = changelog_manager.cmd_changelog(args_status)
            data = json.loads(mock_stdout.getvalue())
        self.assertEqual(ret, 0)
        self.assertEqual(data["target"]["name"], "CHANGELOG.md")
        self.assertGreater(data["target"]["lines"], 0)

    def test_same_day_repeat_fix_emits_warning(self):
        parser = changelog_manager.argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="subcommand")
        changelog_manager.register_parser(sub)
        a1 = parser.parse_args(["changelog", "add", "--path", str(self.root), "--type", "fix", "--title", "Fix A", "--files", "app.js"])
        a2 = parser.parse_args(["changelog", "add", "--path", str(self.root), "--type", "fix", "--title", "Fix B", "--files", "app.js"])
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(changelog_manager.cmd_changelog(a1), 0)
            self.assertEqual(changelog_manager.cmd_changelog(a2), 0)
            self.assertIn("Warning: 1 same-day fix entry/entries already recorded overlapping app.js", out.getvalue())

    def test_pr_description_subcommand_from_changelog_and_plan(self):
        (self.root / "CHANGELOG.md").write_text(
            "# Changelog\n\n## [2026-11-25] feat: Step 4 UX\n- **Summary**: Added review undo\n- **Verification**: unittest (29 passed)\n",
            encoding="utf-8",
        )
        todo_dir = self.root / ".TODO"
        todo_dir.mkdir(parents=True, exist_ok=True)
        (todo_dir / "demo_plan.md").write_text(
            "# Demo Plan\n\n## Milestone 1: Backend Undo\n- [x] **repo.py**: Added undo\n",
            encoding="utf-8",
        )
        parser = changelog_manager.argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="subcommand")
        changelog_manager.register_parser(sub)
        args = parser.parse_args(["changelog", "pr-description", "--path", str(self.root), "--plan", "demo_plan", "--json"])
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            ret = changelog_manager.cmd_changelog(args)
            data = json.loads(out.getvalue())
        self.assertEqual(ret, 0)
        self.assertEqual(data["milestones"], ["Milestone 1: Backend Undo"])
        self.assertIn("Added review undo", data["markdown"])
        self.assertIn("unittest (29 passed)", data["markdown"])

    def test_root_alias_lf_writes_and_escaped_commit_hint(self):
        parser = changelog_manager.argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="subcommand")
        changelog_manager.register_parser(sub)
        args = parser.parse_args([
            "changelog", "add",
            "--root", str(self.root),
            "--type", "feat",
            "--title", 'Fix "quoted" $var `cmd`',
            "--summary", 'Updated `foo` & "$bar"',
        ])
        with patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(changelog_manager.cmd_changelog(args), 0)
            output = out.getvalue()
        self.assertIn('commit-hint --title "Fix \\"quoted\\" \\$var \\`cmd\\`" --why "Updated \\`foo\\` & \\"\\$bar\\""', output)
        raw_bytes = (self.root / "CHANGELOG.md").read_bytes()
        self.assertNotIn(b"\r\n", raw_bytes)
        args_status = parser.parse_args(["changelog", "status", "--root", str(self.root), "--json"])
        with patch("sys.stdout", new_callable=io.StringIO) as out2:
            self.assertEqual(changelog_manager.cmd_changelog(args_status), 0)
            self.assertEqual(json.loads(out2.getvalue())["target"]["name"], "CHANGELOG.md")

    def test_add_category_scope_and_plan_aliases(self):
        parser = changelog_manager.argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="subcommand")
        changelog_manager.register_parser(sub)
        args = parser.parse_args([
            "changelog", "add",
            "--path", str(self.root),
            "--category", "added",
            "--scope", "timestamps",
            "--plan", "demo_plan",
            "--title", "Alias test",
        ])
        self.assertEqual(args.type, "added")
        self.assertEqual(args.scope, "timestamps")
        self.assertEqual(args.plan, "demo_plan")
        with patch("sys.stdout", new_callable=io.StringIO) as out_plan:
            self.assertEqual(changelog_manager.cmd_changelog(args), 0)
            self.assertNotIn("commit-hint --title", out_plan.getvalue())

    def test_add_suppresses_commit_hint_only_when_plan_is_set(self):
        parser = changelog_manager.argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="subcommand")
        changelog_manager.register_parser(sub)
        args_no_plan = parser.parse_args(["changelog", "add", "--path", str(self.root), "--title", "No plan"])
        with patch("sys.stdout", new_callable=io.StringIO) as out_default:
            self.assertEqual(changelog_manager.cmd_changelog(args_no_plan), 0)
            self.assertIn("commit-hint --title", out_default.getvalue())
        args_with_plan = parser.parse_args(["changelog", "add", "--path", str(self.root), "--plan", "my_plan", "--title", "With plan"])
        with patch("sys.stdout", new_callable=io.StringIO) as out_plan:
            self.assertEqual(changelog_manager.cmd_changelog(args_with_plan), 0)
            self.assertNotIn("commit-hint --title", out_plan.getvalue())

    def test_add_summary_fallback_message_alias_and_missing_title_error(self):
        parser = changelog_manager.argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="subcommand")
        changelog_manager.register_parser(sub)
        args_sum = parser.parse_args(["changelog", "add", "--path", str(self.root), "--summary", "Derived from summary"])
        with patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(changelog_manager.cmd_changelog(args_sum), 0)
        text = (self.root / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("Derived from summary", text)

        args_msg = parser.parse_args(["changelog", "add", "--path", str(self.root), "-m", "Short title"])
        with patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(changelog_manager.cmd_changelog(args_msg), 0)
        self.assertIn("Short title", (self.root / "CHANGELOG.md").read_text(encoding="utf-8"))

        args_empty = parser.parse_args(["changelog", "add", "--path", str(self.root)])
        with patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(changelog_manager.cmd_changelog(args_empty), 2)
            self.assertIn("--title (or --summary) is required", err.getvalue())


if __name__ == "__main__":
    unittest.main()
