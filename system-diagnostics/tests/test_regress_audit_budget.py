#!/usr/bin/env python3
"""Budget delta rows and findings (``regress_checks.budget_delta``)."""

import unittest

from _regress_fixtures import RepoCase, commit, needs_git, write
import regress_checks as rc


def lines(n: int) -> str:
    return "".join(f"x{i} = {i}\n" for i in range(n))


@needs_git
class TestBudget(RepoCase):
    def delta(self, base_src: str, head_src: str) -> tuple[list, list]:
        write(self.root, "m.py", base_src)
        base = commit(self.root)
        write(self.root, "m.py", head_src)
        head = commit(self.root)
        return rc.budget_delta(self.root, base, head, ["m.py", "notes.md"])

    def test_crossing_soft_and_hard_limits(self) -> None:
        rows, found = self.delta(lines(300), lines(360))
        self.assertEqual((rows[0]["delta"], [f["kind"] for f in found]), (60, ["crossed-350"]))
        _, found = self.delta(lines(300), lines(520))
        self.assertEqual([f["kind"] for f in found], ["crossed-500"])

    def test_already_over_does_not_recross(self) -> None:
        _, found = self.delta(lines(400), lines(410))
        self.assertEqual(found, [])

    def test_shrink_is_negative_delta(self) -> None:
        rows, found = self.delta(lines(400), lines(100))
        self.assertEqual((rows[0]["delta"], found), (-300, []))

    def test_new_long_function(self) -> None:
        body = "def big():\n" + "    x = 1\n" * 45
        _, found = self.delta("def big():\n    return 1\n", body)
        self.assertEqual([f["kind"] for f in found], ["new-long-function"])


if __name__ == "__main__":
    unittest.main()
