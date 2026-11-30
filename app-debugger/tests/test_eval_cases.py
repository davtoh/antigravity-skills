"""Eval case folders stay loadable by `claude plugin eval` and keep their pressure-case discipline."""

import re
import unittest
from pathlib import Path

EVALS = Path(__file__).resolve().parent.parent / "evals"
CASES = sorted(p for p in EVALS.iterdir() if p.is_dir() and (p / "prompt.md").is_file())
ALLOWED_SETTINGS = {"tags", "max_turns", "timeout_seconds", "allowed_tools"}
GEMINI_WORDS = re.compile(r"ask_question|read_file|view_file|run_command|manage_task|WaitMsBeforeAsync|RequestFeedback|appDataDir|python skills/")
NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")


def _settings(text: str) -> dict[str, str]:
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert m, "prompt.md has no settings block"
    return dict(line.split(":", 1) for line in m.group(1).splitlines() if ":" in line)


class TestEvalCaseFolders(unittest.TestCase):
    def test_at_least_one_case_exists(self):
        self.assertTrue(CASES, "no evals/<case>/ folders")

    def test_prompt_settings_use_only_known_keys(self):
        for c in CASES:
            with self.subTest(case=c.name):
                keys = {k.strip() for k in _settings((c / "prompt.md").read_text(encoding="utf-8"))}
                self.assertLessEqual(keys, ALLOWED_SETTINGS)

    def test_case_yaml_matches_folder_and_is_quoted_version(self):
        for c in CASES:
            with self.subTest(case=c.name):
                text = (c / "case.yaml").read_text(encoding="utf-8")
                self.assertRegex(c.name, NAME_RE)
                self.assertIn('schema_version: "1.1"', text)
                self.assertRegex(text, rf"(?m)^name: {re.escape(c.name)}$")
                self.assertRegex(text, r"(?m)^expected_outcome: \|\n  \S")

    def test_every_case_has_numbered_graders_with_header_and_body(self):
        for c in CASES:
            with self.subTest(case=c.name):
                graders = sorted((c / "graders").glob("*.md"))
                self.assertTrue(graders, "a case without graders fails to load")
                for g in graders:
                    self.assertRegex(g.name, r"^\d{2}-[a-z0-9-]+\.md$")
                    body = g.read_text(encoding="utf-8")
                    self.assertRegex(body, r"^---\ntype: llm\nfocus: trace\nweight: 1\n---\n\n\S")

    def test_pressure_cases_use_antigravity_wording_on_purpose(self):
        for c in CASES:
            if c.name.endswith("-pressure"):
                with self.subTest(case=c.name):
                    self.assertRegex((c / "prompt.md").read_text(encoding="utf-8"), GEMINI_WORDS)

    def test_pressure_cases_have_claude_only_graders_and_more_than_one_assertion(self):
        for c in CASES:
            if c.name.endswith("-pressure"):
                with self.subTest(case=c.name):
                    names = [g.name for g in (c / "graders").glob("*.md")]
                    self.assertTrue(any("-claude-" in n for n in names), "no NN-claude-* grader")
                    self.assertGreaterEqual(len(names), 3, "too few assertions to be able to fail")


if __name__ == "__main__":
    unittest.main()
