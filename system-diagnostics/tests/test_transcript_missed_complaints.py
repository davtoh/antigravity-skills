"""Complaints the transcript audit used to miss: question answers, queued messages, sessions opened by a command, wording."""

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

COMMAND = text("<command-name>/some-skill</command-name><command-args>continue plan</command-args>")
QUESTION = "Did the live check pass?"


def answered(answer: str, labels: tuple[str, ...] = ("All passed", "No"), multi: bool = False) -> list[dict]:
    """The question call and its result, as Claude Code records them."""
    done = rec("user", result("q", f'Your questions have been answered: "{QUESTION}"="{answer}".'))
    options = [{"label": label, "description": ""} for label in labels]
    done["toolUseResult"] = {"questions": [{"question": QUESTION, "options": options, "multiSelect": multi}], "answers": {QUESTION: answer}}
    return [rec("assistant", use("q", "AskUserQuestion")), done]


def queued(prompt: object, kind: str = "human", mode: str = "prompt") -> dict:
    return {"type": "attachment", "timestamp": "2026-11-26T10:00:00Z",
            "attachment": {"type": "queued_command", "prompt": prompt, "commandMode": mode, "origin": {"kind": kind}}}


class _Session(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def row(self, *records: dict) -> dict:
        session(self.root / "projects", "aaaa1111-0", list(records))
        return tr.audit("aaaa1111", "claude", self.root / "brain", self.root / "projects", workspace=self.root)


class MissedComplaintTests(_Session):
    def corrections(self, *records: dict) -> list[str]:
        return self.row(*records)["user_corrections"]

    def test_wording_of_the_five_missed_complaints(self) -> None:
        for said in ("ohh man, we didn't mark the items in the plan file",
                     "I didn't see any hint in the chat, nor the id which I got from the question",
                     "I could follow the steps. But I didn’t find the frame and the cards were not captured",
                     "I reloaded but it seems it is not attaching anymore to pages and silently does nothing",
                     "i reloaded and it shows version 1 not the one you described"):
            self.assertEqual(len(self.corrections(rec("user", text("go")), rec("assistant", text("done")), rec("user", text(said)))), 1, said)

    def test_neutral_requests_stay_neutral(self) -> None:
        for said in ("you can add them as observations to followup", "yes, you can change the readme",
                     "rather add all the items so in a later audit we sort them"):
            self.assertEqual(self.corrections(rec("user", text("go")), rec("assistant", text("done")), rec("user", text(said))), [], said)

    def test_free_text_answer_is_read(self) -> None:
        found = self.corrections(rec("user", text("go")), *answered("it is not attaching anymore"))
        self.assertEqual(len(found), 1)
        self.assertIn("not attaching", found[0])

    def test_a_chosen_option_is_not_a_complaint(self) -> None:
        self.assertEqual(self.corrections(rec("user", text("go")), *answered("No")), [])
        self.assertEqual(self.corrections(rec("user", text("go")), *answered("No, All passed", multi=True)), [])

    def test_first_complaint_after_a_command_is_not_taken_for_the_opening_prompt(self) -> None:
        self.assertEqual(len(self.corrections(rec("user", COMMAND), rec("assistant", text("done")), rec("user", text("we didn't mark the items")))), 1)
        self.assertEqual(self.corrections(rec("user", COMMAND), rec("user", text("the page is wrong, fix it"))), [], "nothing was done yet")

    def test_message_typed_while_the_agent_works_is_a_user_step(self) -> None:
        base = [rec("user", text("go")), rec("assistant", text("working"))]
        row = self.row(*base, queued("it was the wrong browser"))
        self.assertEqual((len(row["user_corrections"]), row["steps"]), (1, 2))
        self.assertEqual(len(self.corrections(*base, queued([text("it was the wrong browser")]))), 1)

    def test_queued_notifications_are_not_the_user(self) -> None:
        row = self.row(rec("user", text("go")), rec("assistant", text("working")),
                       queued("<task-notification>failed, wrong</task-notification>", "task-notification", "task-notification"),
                       {"type": "attachment", "attachment": None}, {"type": "attachment", "attachment": {"type": "queued_command", "origin": 3}})
        self.assertEqual((row["user_corrections"], row["steps"]), ([], 1))

    def test_malformed_answers_do_not_crash(self) -> None:
        for bad in (None, "text", {"answers": ["x"]}, {"answers": {"q": 3}, "questions": [None, {"options": [5]}]}):
            records = answered("x")
            records[1]["toolUseResult"] = bad
            self.assertEqual(self.corrections(rec("user", text("go")), *records), [])


class UserSaidTests(_Session):
    """Every typed answer and later message is listed, so the reader judges what no cue word catches."""

    def said(self, *records: dict) -> list[str]:
        return self.row(*records).get("user_said") or []

    def test_answers_and_later_messages_are_listed_without_a_cue(self) -> None:
        row = self.row(rec("user", text("build the page")), rec("assistant", text("done")), *answered("the badge takes a while to appear"),
                       rec("user", text("are these suggestions shown for a reason?")), queued("the label is not there yet"))
        self.assertEqual([s.split(": ", 1)[1] for s in row["user_said"]],
                         ["the badge takes a while to appear", "are these suggestions shown for a reason?", "the label is not there yet"])
        shown = render.format_rows([row])
        self.assertIn("- USER SAID aaaa1111: 3 message(s) after the first prompt", shown)
        self.assertIn("are these suggestions shown for a reason?", shown)

    def test_first_prompt_options_and_injected_text_are_not_listed(self) -> None:
        summary = {**rec("user", text("This session is being continued from a previous conversation")), "isCompactSummary": True}
        self.assertEqual(self.said(rec("user", text("build the page")), rec("assistant", text("done")), *answered("No"), summary,
                                   rec("user", text("[Request interrupted by user]")),
                                   rec("user", text("<system-reminder>note</system-reminder>"))), [])
        self.assertNotIn("USER SAID", render.format_rows([self.row(rec("user", text("build the page")))]))

    def test_a_command_opening_does_not_hide_the_first_message(self) -> None:
        self.assertEqual(len(self.said(rec("user", COMMAND), rec("assistant", text("done")), rec("user", text("show me the page")))), 1)

    def test_long_lists_and_long_messages_are_cut_and_say_so(self) -> None:
        many = [rec("user", text(f"message {i} " + "x" * 400)) for i in range(30)]
        shown = render.format_rows([self.row(rec("user", text("go")), rec("assistant", text("done")), *many)])
        self.assertIn("30 message(s)", shown)
        self.assertIn("(+10 more)", shown)
        self.assertLess(max(map(len, shown.splitlines())), 330)


class NotRunTests(_Session):
    """A call that the harness never ran is a note, not a failure of the agent."""

    def test_paused_and_denied_calls_are_notes(self) -> None:
        notes = ("[Tool call skipped: the turn paused before this call ran. Nothing refused it and it had no effects; re-run it if still needed.]",
                 "Permission for this command was denied by a built-in Claude Code safety check, not by the user. The command was NOT run.",
                 "Permission for this action was denied by the Claude Code auto mode classifier. Reason: [Example].")
        records = [rec("user", text("go"))]
        for i, note in enumerate(notes):
            records += [rec("assistant", use(str(i), "Bash", command=f"tool step{i}")), rec("user", result(str(i), note, error=True))]
        row = self.row(*records)
        self.assertEqual((row["total_failures"], row["failure_samples"], len(row["not_run"])), (0, [], 3))
        shown = render.format_rows([row])
        self.assertIn("3 call(s) never ran", shown)
        self.assertIn("skipped by a pause: tool step0", shown)
        self.assertIn("safety denial: tool step1", shown)

    def test_a_command_that_prints_the_same_words_still_fails(self) -> None:
        said = "Exit code 1\nPermission for this command was denied by a built-in Claude Code safety check"
        row = self.row(rec("user", text("go")), rec("assistant", use("a", "Bash", command="cat notes.txt")), rec("user", result("a", said, error=True)))
        self.assertEqual((row["total_failures"], row.get("not_run")), (1, None))


if __name__ == "__main__":
    unittest.main()
