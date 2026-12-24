"""Tracked files edited by shell commands, and slow commands that several sessions ran (synthetic sessions only)."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent / "scripts", HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import transcript_claude_render as render  # noqa: E402
import transcript_router as tr  # noqa: E402
from _claude_fixtures import rec, result, session, text, use  # noqa: E402
from transcript_claude_shell import shell_edits  # noqa: E402
from transcript_sources import project_slug  # noqa: E402

TRACKED = {"src/a.py", "src/b.py", "docs/n.md", ".TODO/p.md"}
SCRIPT = "from pathlib import Path\np = Path('src/a.py')\np.write_text(p.read_text())\n"


class TestShellEdits(unittest.TestCase):
    def test_commands_that_write_a_tracked_file(self) -> None:
        cases = {
            "sed -i '' 's/a/b/' src/a.py src/b.py": ["src/a.py", "src/b.py"],
            "perl -pi -e 's/a/b/' src/a.py": ["src/a.py"],
            "echo x >> docs/n.md && ls": ["docs/n.md"],
            "echo x > \"/repo/docs/n.md\"": ["docs/n.md"],
            "date | tee -a ./docs/n.md": ["docs/n.md"],
            "cat > docs/n.md <<'EOF'\nsed -i x src/a.py\nEOF": ["docs/n.md"],
            f"python3 - <<'EOF'\n{SCRIPT}EOF": ["src/a.py"],
            f"cat > /tmp/fix.py <<'EOF'\n{SCRIPT}EOF\npython3 /tmp/fix.py": ["src/a.py"],
            "python3 -c \"open('src/b.py', 'w').write('x')\"": ["src/b.py"],
        }
        for command, want in cases.items():
            self.assertEqual(shell_edits(command, TRACKED, "/repo"), want, command)

    def test_commands_that_only_read_or_write_elsewhere(self) -> None:
        for command in ("sed -n 1,5p src/a.py", "cat src/a.py > /tmp/copy.txt", "python3 src/a.py 2>&1", "grep -i x src/a.py",
                        "python3 - <<'EOF'\nprint(open('src/a.py').read())\nEOF", "git diff src/a.py >/dev/null",
                        "sed -i '' s/a/b/ /tmp/x.txt; cat src/a.py",
                        f"cat > new_test.txt <<'EOF'\n{SCRIPT}EOF"):
            self.assertEqual(shell_edits(command, TRACKED, "/repo"), [], command)


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def row(self, sid: str, records: list, slug: str = "-proj") -> dict:
        session(self.root / "projects", sid, records, slug=slug)
        return tr.audit(sid, "claude", self.root, self.root / "projects", workspace=self.root)


class TestShellEditRow(_Base):
    def setUp(self) -> None:
        super().setUp()
        for name in ("src/a.py", ".TODO/p.md"):
            (self.root / name).parent.mkdir(exist_ok=True)
            (self.root / name).write_text("x\n", encoding="utf-8")
        for args in (["init", "-q"], ["add", "src", ".TODO"]):
            subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)
        self.slug = project_slug(self.root)

    def edited(self, command: str, output: dict, slug: str = "", sid: str = "aaaa1111-0") -> dict:
        plan = use("1", "Edit", file_path=str(self.root / ".TODO/p.md"), old_string="a", new_string="b")
        return self.row(sid, [rec("assistant", plan, use("2", "Bash", command=command)), rec("user", result("1", "ok"), output)], slug or self.slug)

    def test_a_shell_edit_is_listed_is_no_failure_and_ends_plan_only(self) -> None:
        row = self.edited("sed -i '' s/x/y/ src/a.py", result("2", ""))
        self.assertEqual((row["shell_edits"], row["total_failures"]), (["src/a.py"], 0))
        self.assertNotIn("plan_only_edits", row)
        self.assertIn("- NOTE aaaa1111: shell commands wrote to at least 1 tracked file(s) (informational): src/a.py", render.format_rows([row]))

    def test_a_shell_edit_of_the_plan_itself_keeps_plan_only(self) -> None:
        self.assertTrue(self.edited("echo y >> .TODO/p.md", result("2", ""))["plan_only_edits"])

    def test_a_failed_command_and_a_session_of_another_folder_are_not_listed(self) -> None:
        command = "sed -i '' s/x/y/ src/a.py"
        for row in (self.edited(command, result("2", "Exit code 1\nno", True)), self.edited(command, result("2", ""), "-other", "aaaa2222-0")):
            self.assertNotIn("shell_edits", row)
            self.assertTrue(row["plan_only_edits"])


class TestSharedSlowCommands(_Base):
    SUITE = "python3 -m unittest discover -s tests"

    def ran(self, sid: str, command: str, seconds: int) -> dict:
        end = f"2026-11-26T10:{seconds // 60:02d}:{seconds % 60:02d}.000Z"
        return self.row(sid, [rec("assistant", use("1", "Bash", command=command), ts="2026-11-26T10:00:00.000Z"), rec("user", result("1", "ok"), ts=end)])

    def test_a_slow_command_of_two_sessions_is_named_once(self) -> None:
        rows = [self.ran("bbbb1111-0", f"cd /repo && {self.SUITE} > /tmp/one.log 2>&1; echo done", 180),
                self.ran("bbbb2222-0", f"{self.SUITE} > /tmp/two.log 2>&1", 240), self.ran("bbbb3333-0", self.SUITE, 60)]
        out = render.format_rows(rows)
        self.assertIn(f"- SHARED SLOW COMMAND: 2 sessions (bbbb1111, bbbb2222) ran `{self.SUITE}`, up to 4 min each", out)
        self.assertEqual(out.count("SHARED SLOW"), 1)

    def test_one_session_or_a_short_run_is_not_named(self) -> None:
        rows = [self.ran("cccc1111-0", self.SUITE, 180), self.ran("cccc2222-0", self.SUITE, 119), self.ran("cccc3333-0", "echo done", 180)]
        self.assertNotIn("SHARED SLOW", render.format_rows([*rows, self.ran("cccc4444-0", "echo done", 180)]))

    def test_a_background_command_ends_with_its_notification(self) -> None:
        def ran(sid: str, minute: int) -> dict:
            return self.row(sid, [
                rec("assistant", use("1", "Bash", command=self.SUITE), ts="2026-11-26T10:00:00.000Z"),
                rec("user", result("1", "Command running in background with ID: b12xy. Output is being written to: /tmp/x"), ts="2026-11-26T10:00:01.000Z"),
                rec("user", text("<task-notification>\n<task-id>b12xy</task-id>\n<status>completed</status></task-notification>"), ts=f"2026-11-26T10:{minute:02d}:00.000Z")])
        self.assertIn("SHARED SLOW COMMAND", render.format_rows([ran("dddd1111-0", 3), ran("dddd2222-0", 5)]))
        self.assertNotIn("SHARED SLOW COMMAND", render.format_rows([ran("dddd1111-0", 1), ran("dddd2222-0", 5)]))


if __name__ == "__main__":
    unittest.main()
