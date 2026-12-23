"""Complaints the transcript audit used to miss: question answers, queued messages, sessions opened by a command, wording."""

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent / "scripts", HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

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


class MissedComplaintTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def row(self, *records: dict) -> dict:
        session(self.root / "projects", "aaaa1111-0", list(records))
        return tr.audit("aaaa1111", "claude", self.root / "brain", self.root / "projects", workspace=self.root)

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


if __name__ == "__main__":
    unittest.main()
