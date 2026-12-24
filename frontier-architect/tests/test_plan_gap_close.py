"""Closing a tool gap with the commit that fixed it hides it from the queue, the scaffold and ``next``."""

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_engine  # noqa: E402

GAP = "The size check stops at the first file over budget and hides the others"
OTHER = "The log viewer drops the last line of a run"


class _GapBase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / ".TODO").mkdir()
        for slug in ("demo", "second"):
            (self.root / ".TODO" / f"{slug}.md").write_text(
                f"# {slug}\n\nTests: `pytest tests/`\n\n## Milestone 1: A\n- [ ] **a.py**: add\n", encoding="utf-8", newline="\n")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "-m", "fix: the check")
        self.sha = self.git("rev-parse", "HEAD").strip()
        for slug, gap in (("demo", GAP), ("second", GAP), ("demo", OTHER)):
            milestone = "2" if gap == OTHER else "1"
            self.run_cli("init", f".TODO/{slug}.md")
            self.run_cli("retrospective", slug, "--milestone", milestone, "--tri", "5,5,5,5", "--steps", "9", "--retries", "0", "--tool-gap", gap)

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, text=True).stdout

    def run_cli(self, *argv: str) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = plan_engine.main(list(argv), root=self.root)
        return code, buf.getvalue()

    def gaps(self, slug: str) -> list[str]:
        rows = json.loads((self.root / f".frontier/plans/{slug}/retrospectives.json").read_text(encoding="utf-8"))
        return [g for r in rows for g in r["tool_gaps"]]

    def queue(self) -> str:
        return (self.root / ".frontier" / "LEARN_QUEUE.md").read_text(encoding="utf-8")

    def log_gap(self, text: str) -> None:
        self.run_cli("retrospective", "second", "--milestone", "2", "--tri", "5,5,5,5", "--steps", "9", "--retries", "0", "--tool-gap", text)


class GapCloseTests(_GapBase):
    def test_every_retrospective_refreshes_the_queue_while_the_plan_is_open(self) -> None:
        self.assertIn(GAP, self.queue())
        self.log_gap("A new gap in the export step")
        self.assertIn("A new gap in the export step", self.queue())
        (self.root / ".frontier" / "LEARN_QUEUE.md").unlink()
        self.run_cli("retrospective", "second", "--milestone", "2", "--refuted-by", "the live check failed")
        self.assertIn(GAP, self.queue(), "an amended retrospective refreshes it too")

    def test_a_closed_gap_is_kept_with_its_commit_and_hidden_everywhere(self) -> None:
        self.assertIn(GAP, self.run_cli("next", "demo")[1])
        code, out = self.run_cli("retrospective", "--close-gap", "size check stops", "--commit", self.sha)
        self.assertEqual(code, 0, out)
        closed = f"[fixed] {GAP} ({self.sha[:7]})"
        self.assertEqual((self.gaps("demo"), self.gaps("second")), ([closed, OTHER], [closed]))
        self.assertNotIn(GAP, self.queue())
        self.assertIn(OTHER, self.queue())
        self.assertNotIn(GAP, (self.root / ".frontier/plans/demo/LEARNING_SCAFFOLD.md").read_text(encoding="utf-8"))
        shown = self.run_cli("next", "demo")[1]
        self.assertNotIn(GAP, shown)
        self.assertIn(OTHER, shown)
        for slug in ("demo", "second"):
            self.assertIn(closed, (self.root / f".TODO/ledger/{slug}.json").read_text(encoding="utf-8"), "other machines must see it")

    def test_refusals_change_nothing(self) -> None:
        cases = ((("--close-gap", "size check"), "--commit"),
                 (("--close-gap", "size check", "--commit", "0" * 40), "no commit"),
                 (("--close-gap", "never recorded", "--commit", self.sha), "No open tool gap"),
                 (("--close-gap", " the ", "--commit", self.sha), "2 open tool gaps"))
        for flags, said in cases:
            code, out = self.run_cli("retrospective", *flags)
            self.assertEqual(code, 1, flags)
            self.assertIn(said, out)
        self.assertEqual((self.gaps("demo"), self.gaps("second")), ([GAP, OTHER], [GAP]))

    def test_closing_twice_says_there_is_nothing_open(self) -> None:
        self.run_cli("retrospective", "--close-gap", GAP, "--commit", self.sha)
        code, out = self.run_cli("retrospective", "--close-gap", GAP, "--commit", self.sha)
        self.assertEqual(code, 1)
        self.assertIn("No open tool gap", out)
        self.assertEqual(self.gaps("second"), [f"[fixed] {GAP} ({self.sha[:7]})"])


class AdvanceNamesGapsTests(_GapBase):
    """``advance`` names open gaps that mention a changed file, and never closes one."""

    def advance(self, *changed: str) -> str:
        for name in changed:
            (self.root / name).write_text("x = 1\n", encoding="utf-8")
        return self.run_cli("advance", "demo", "--milestone", "1")[1]

    def test_an_open_gap_that_names_a_changed_file_is_printed_and_stays_open(self) -> None:
        gap = "log-viewer drops the last line of a run when the file has no newline at its end"
        self.log_gap(gap)
        out = self.advance("log_viewer.py")
        self.assertIn(gap, out)
        self.assertIn("--close-gap 'log-viewer drops the last line", out)
        self.assertIn("--commit HEAD", out)
        self.assertNotIn(GAP, out)
        self.assertIn(gap, self.gaps("second"))

    def test_an_engine_subcommand_names_its_module(self) -> None:
        self.log_gap("plan_engine verify adopts a run it did not start")
        self.assertIn("adopts a run it did not start", self.advance("plan_verify.py"))

    def test_a_common_word_or_a_longer_name_is_not_a_mention(self) -> None:
        self.log_gap("test_log_viewer_runs is slow, and a run of the viewer is not listed")
        self.assertNotIn("--close-gap", self.advance("log_viewer.py", "run.py", "viewer.py"))

    def test_a_changed_entry_point_does_not_list_every_gap_that_names_the_tool(self) -> None:
        self.log_gap("plan_engine.py status and diagnose.py scan print different totals")
        self.assertNotIn("--close-gap", self.advance("plan_engine.py", "diagnose.py"))

    def test_a_long_list_is_cut_and_says_how_many_are_left(self) -> None:
        for i in range(7):
            self.run_cli("retrospective", "second", "--milestone", str(i + 2), "--tri", "5,5,5,5", "--steps", "9", "--retries", "0",
                         "--tool-gap", f"case {i}: log_viewer.py drops a line")
        out = self.advance("log_viewer.py")
        self.assertEqual(out.count("--close-gap"), 5)
        self.assertIn("... and 2 more", out)

    def test_a_committed_milestone_uses_the_files_of_its_commit(self) -> None:
        self.log_gap("`log_viewer.py` drops the last line")
        (self.root / "log_viewer.py").write_text("x = 1\n", encoding="utf-8")
        (self.root / ".gitignore").write_text(".frontier/\n", encoding="utf-8")
        self.git("add", ".")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q", "-m", "fix: viewer")
        sha = self.git("rev-parse", "HEAD").strip()
        self.assertRegex(self.advance(), rf"--close-gap .*--commit {sha[:7]}")


if __name__ == "__main__":
    unittest.main()
