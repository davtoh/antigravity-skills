#!/usr/bin/env python3
"""Every ``regress-audit`` finding names its commit, also after merges, a rebase and ``format-patch``/``am``."""

import unittest

from _regress_fixtures import RepoCase, commit, git, needs_git, write
from test_regress_audit_uncommitted import LONG_FN, audit
import regress_audit as ra
import regress_origin as origin

SKILL = "---\nname: s\ndescription: d\n---\n# S\n\n## Gate\n"


@needs_git
class TestOrigin(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        write(self.root, "a.py", "x = 1\n")
        write(self.root, "s/SKILL.md", SKILL)
        write(self.root, "s/evals/evals.json", '{"evals": []}')
        commit(self.root, "base")
        git(self.root, "checkout", "-q", "-b", "feat")

    def _noise(self, n: int, name: str = "n") -> None:
        for i in range(n):
            write(self.root, f"{name}{i}.txt", "x")
            commit(self.root, f"{name} {i}")

    def _only(self) -> dict:
        found = audit(self.root)[1]["findings"]
        self.assertEqual(len(found), 1, found)
        return found[0]

    def test_names_the_commit_and_not_later_edits_of_the_file(self) -> None:
        self._noise(3)
        write(self.root, "a.py", LONG_FN)
        sha = commit(self.root, "grow big()")
        self._noise(2, "m")
        write(self.root, "a.py", LONG_FN + "    y = 2\n")
        commit(self.root, "touch a.py again")
        found = self._only()["introduced_by"]
        self.assertEqual((found["sha"], found["subject"]), (sha, "grow big()"))

    def test_first_commit_of_the_branch(self) -> None:
        write(self.root, "a.py", LONG_FN)
        sha = commit(self.root, "first")
        self._noise(2)
        self.assertEqual(self._only()["introduced_by"]["sha"], sha)

    def test_uncommitted_code_has_no_commit(self) -> None:
        self._noise(1)
        write(self.root, "a.py", LONG_FN)
        self.assertEqual(origin.label(self._only()), origin.UNCOMMITTED)

    def test_merged_branch_names_its_own_commit(self) -> None:
        git(self.root, "checkout", "-q", "-b", "side")
        write(self.root, "a.py", LONG_FN)
        sha = commit(self.root, "on side")
        git(self.root, "checkout", "-q", "feat")
        self._noise(1)
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge side", "side")
        self.assertEqual(self._only()["introduced_by"]["sha"], sha)

    def test_a_link_broken_by_deleting_another_file(self) -> None:
        write(self.root, "s/ref.md", "r")
        write(self.root, "s/SKILL.md", SKILL + "[r](ref.md)\n")
        commit(self.root, "add link")
        git(self.root, "rm", "-q", "s/ref.md")
        commit(self.root, "drop target")
        found = self._only()
        self.assertEqual((found["kind"], found["introduced_by"]["subject"]), ("dead-link", "drop target"))

    def test_rebase_and_format_patch_keep_id_subject_and_date(self) -> None:
        write(self.root, "a.py", LONG_FN)
        commit(self.root, "feat(x): [M1/2] grow")
        before = self._only()
        git(self.root, "checkout", "-q", "main")
        self._noise(1, "main")
        git(self.root, "checkout", "-q", "feat")
        git(self.root, "rebase", "-q", "main")
        rebased = self._only()
        patch = self.root / ".git" / "p.patch"
        patch.write_bytes((git(self.root, "format-patch", "-1", "--stdout") + "\n").encode())
        git(self.root, "checkout", "-q", "-B", "feat", "main")
        self._noise(1, "other")
        git(self.root, "am", "-q", str(patch))
        applied = self._only()
        self.assertEqual(len({f["introduced_by"]["sha"] for f in (before, rebased, applied)}), 3)
        for later in (rebased, applied):
            self.assertEqual(later["id"], before["id"])
            for key in ("subject", "author_date"):
                self.assertEqual(later["introduced_by"][key], before["introduced_by"][key])

    def test_id_stays_while_the_function_keeps_growing(self) -> None:
        write(self.root, "a.py", LONG_FN)
        first = self._only()
        write(self.root, "a.py", LONG_FN + "    y = 2\n")
        second = self._only()
        self.assertNotEqual(first["detail"], second["detail"])
        self.assertEqual(first["id"], second["id"])

    def test_test_results_are_not_traced_and_the_table_says_so(self) -> None:
        write(self.root, "a.py", LONG_FN)
        commit(self.root, "grow")
        _, report = audit(self.root)
        report["findings"].append(ra.checks.finding("tests", "(repo)", "new-failure", "high", "(t)", 0, "h", "fails"))
        origin.add_origins(self.root, report["refs"], report["findings"])
        table = ra.render_markdown(report)
        self.assertIn("| grow (", table)
        self.assertIn(f"| {origin.NOT_TRACED} |", table)


if __name__ == "__main__":
    unittest.main()
