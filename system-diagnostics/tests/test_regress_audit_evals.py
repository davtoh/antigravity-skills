#!/usr/bin/env python3
"""Eval parity findings (``regress_checks.eval_parity``)."""

import json
import unittest

from _regress_fixtures import RepoCase, commit, needs_git, write
import regress_checks as rc

CASE = {"id": 0, "prompt": "p", "expectations": ["a", "b"]}


def evals(*cases: dict) -> str:
    return json.dumps({"skill_name": "s", "evals": list(cases)})


@needs_git
class TestEvalParity(RepoCase):
    def run_parity(self, base_evals: str, head_evals: str, base_trig: str = "[]", head_trig: str = "[]", modes: dict | None = None) -> set[str]:
        write(self.root, "s/SKILL.md", "# s\n")
        write(self.root, "s/evals/evals.json", base_evals)
        write(self.root, "s/evals/trigger_eval.json", base_trig)
        base = commit(self.root)
        write(self.root, "s/evals/evals.json", head_evals)
        write(self.root, "s/evals/trigger_eval.json", head_trig)
        head = commit(self.root)
        return {f["kind"] for f in rc.eval_parity(self.root, base, head, ["s"], "skills", modes or {})}

    def test_removed_eval(self) -> None:
        self.assertIn("removed-eval", self.run_parity(evals(CASE), evals()))

    def test_loosened_eval(self) -> None:
        loose = {**CASE, "expectations": ["a"]}
        self.assertEqual(self.run_parity(evals(CASE), evals(loose)), {"loosened-eval"})

    def test_trigger_shrank(self) -> None:
        self.assertEqual(self.run_parity(evals(CASE), evals(CASE), '[{"q":1},{"q":2}]', '[{"q":1}]'), {"trigger-shrank"})

    def test_uncovered_mode_and_covered_mode(self) -> None:
        self.assertEqual(self.run_parity(evals(CASE), evals(CASE), modes={"s": ["brandnew"]}), {"uncovered-mode"})
        covered = {**CASE, "prompt": "run the brandnew mode"}
        self.assertEqual(self.run_parity(evals(CASE), evals(covered), modes={"s": ["brandnew"]}), set())

    def test_new_cli_modes_attributed_to_skill(self) -> None:
        write(self.root, "s/SKILL.md", "# s\n")
        write(self.root, "s/scripts/cli.py", 'sub.add_parser("old")\n')
        base = commit(self.root)
        write(self.root, "s/scripts/cli.py", 'sub.add_parser("old")\nsub.add_parser(\n    "fresh-mode")\n')
        head = commit(self.root)
        self.assertEqual(rc.new_cli_modes(self.root, base, head, ["s"]), {"s": ["fresh-mode"]})


    def test_eval_parity_uses_word_boundary_matching(self) -> None:
        running = {**CASE, "prompt": "verify running behavior"}
        self.assertEqual(self.run_parity(evals(CASE), evals(running), modes={"s": ["run"]}), {"uncovered-mode"})
        explicit = {**CASE, "prompt": "invoke the run mode"}
        self.assertEqual(self.run_parity(evals(CASE), evals(explicit), modes={"s": ["run"]}), set())

    def test_multiline_for_tuple_and_action_choices_discovered(self) -> None:
        src = (
            'for name, help_text in (\n'
            '    ("alpha-cmd", "first"),\n'
            '    ("beta-cmd", "second"),\n'
            '):\n'
            '    sub.add_parser(name, help=help_text)\n'
            'p.add_argument("action", choices=("gamma-act", "delta-act"))\n'
        )
        found = {name for name, _line in rc._names_in(src)}
        self.assertTrue({"alpha-cmd", "beta-cmd", "gamma-act", "delta-act"}.issubset(found))

    def test_non_parser_for_tuple_is_ignored(self) -> None:
        src = (
            'sub.add_parser("real-cmd")\n'
            'for key in ("created_source", "created_cid"):\n'
            '    print(key)\n'
        )
        found = {name for name, _line in rc._names_in(src)}
        self.assertEqual(found, {"real-cmd"})


if __name__ == "__main__":
    unittest.main()
