"""Agent time, waiting time and shared GitHub runs in Claude audits, from synthetic sessions only."""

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

RUN = "51000000001"


def at(minute: int) -> str:
    return f"2026-11-26T10:{minute:02d}:00.000Z"


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def row(self, sid: str, records: list) -> dict:
        session(self.root / "projects", sid, records)
        return tr.audit(sid, "claude", self.root, self.root / "projects", workspace=self.root)


class TestSessionTime(_Base):
    def test_waiting_for_an_answer_and_time_between_turns_are_not_agent_time(self) -> None:
        row = self.row("aaaa1111-0", [
            rec("user", text("go"), ts=at(0)),
            rec("assistant", use("q", "AskUserQuestion"), ts=at(2)),
            rec("user", result("q", "answered"), ts=at(12)),
            rec("assistant", text("done"), ts=at(15)),
            rec("user", text("one more thing"), ts=at(45)),
            rec("assistant", text("done again"), ts=at(46)),
        ])
        self.assertEqual(row["session_time"], {"agent_s": 360, "waiting_s": 600, "between_turns_s": 1800, "answers": 1})
        self.assertIn("- TIME aaaa1111: agent 6 min; waiting 10 min for 1 answer(s); 30 min between turns", render.format_rows([row]))

    def test_a_task_notification_and_a_message_typed_during_work_stay_agent_time(self) -> None:
        row = self.row("aaaa2222-0", [
            rec("user", text("go"), ts=at(0)),
            rec("assistant", text("the suite runs"), ts=at(1)),
            rec("user", text("<task-notification>finished</task-notification>"), ts=at(5)),
            rec("assistant", use("1", "Bash", command="ls"), ts=at(6)),
            rec("user", result("1", "ok"), ts=at(7)),
            rec("user", text("also check the docs"), ts=at(8)),
        ])
        self.assertEqual((row["session_time"]["agent_s"], row["session_time"]["between_turns_s"]), (480, 0))

    def test_missing_or_equal_times_add_no_note(self) -> None:
        for ts in ("", "not a time", at(0)):
            row = self.row("aaaa3333-0", [rec("user", text("go"), ts=ts), rec("assistant", text("ok"), ts=ts)])
            self.assertNotIn("session_time", row)
            self.assertNotIn("- TIME", render.format_rows([row]))


class TestSharedRuns(_Base):
    def opened(self, sid: str, command: str) -> dict:
        return self.row(sid, [rec("assistant", use("1", "Bash", command=command)), rec("user", result("1", "log"))])

    def test_a_run_opened_by_two_sessions_is_named_once_with_both(self) -> None:
        rows = [self.opened("bbbb1111-0", f"gh run view {RUN} --log-failed > ci.log; gh run view {RUN}"),
                self.opened("bbbb2222-0", f"gh api repos/o/r/actions/runs/{RUN}/jobs"),
                self.opened("bbbb3333-0", "gh run view 51000000002")]
        out = render.format_rows(rows)
        self.assertIn(f"- SHARED RUN {RUN}: opened by 2 sessions (bbbb1111, bbbb2222)", out)
        self.assertEqual(out.count("SHARED RUN"), 1)

    def test_only_a_run_id_counts(self) -> None:
        cases = {f"gh run view --log-failed {RUN}": [RUN], f"gh run download {RUN}": [RUN], f"gh run view --job {RUN}": [],
                 "gh run list --limit 100000000": [], f"echo {RUN}": [], f"cat > n.md <<'EOF'\ngh run view {RUN}\nEOF": []}
        for command, want in cases.items():
            self.assertEqual(self.opened("cccc1111-0", command).get("github_runs", []), want, command)


if __name__ == "__main__":
    unittest.main()
