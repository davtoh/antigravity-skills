"""`regress-audit --due`: a full audit is due only when skill code changed since the last one on this branch."""

import json
import sys
import unittest

from _regress_fixtures import RepoCase, commit, git, needs_git, write
from test_regress_audit_cli import PASS, args, run
import regress_record

FULL = f'"{sys.executable}" -m unittest'


class _SkillBranch(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        write(self.root, ".gitignore", ".diagnostics/\n.frontier/\n__pycache__/\n")
        write(self.root, "test_x.py", PASS)
        write(self.root, "demo/SKILL.md", "---\nname: demo\n---\n")
        write(self.root, "demo/scripts/tool.py", "A = 1\n")
        commit(self.root)
        git(self.root, "checkout", "-q", "-b", "feat")

    def due(self) -> dict:
        code, out, err = run(args(self.root, due=True))
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def change(self, rel: str, text: str) -> str:
        write(self.root, rel, text)
        return commit(self.root)


@needs_git
class RegressRecordTests(_SkillBranch):
    def test_only_scripts_assets_and_skill_md_count(self) -> None:
        self.change("demo/references/guide.md", "words\n")
        self.change(".TODO/plan.md", "- [ ] x\n")
        self.change("demo/tests/test_tool.py", "B = 1\n")
        self.change("scripts/host.py", "not a skill\n")
        self.assertFalse(self.due()["due"])
        for rel in ("demo/scripts/tool.py", "demo/assets/a.js", "demo/SKILL.md"):
            self.change(rel, f"changed {rel}\n")
            self.assertIn(rel, self.due()["changed"])

    def test_a_full_audit_clears_it_until_code_changes_again(self) -> None:
        self.change("demo/scripts/tool.py", "A = 2\n")
        self.assertTrue(self.due()["due"])
        run(args(self.root, test_cmd=FULL))
        self.assertFalse(self.due()["due"])
        self.change("demo/references/guide.md", "words\n")
        self.assertFalse(self.due()["due"])
        self.change("demo/scripts/tool.py", "A = 3\n")
        self.assertEqual(self.due()["changed"], ["demo/scripts/tool.py"])

    def test_an_audit_without_tests_is_not_a_full_one(self) -> None:
        self.change("demo/scripts/tool.py", "A = 2\n")
        run(args(self.root, no_tests=True))
        self.assertTrue(self.due()["due"])

    def test_an_audit_whose_tests_never_started_is_not_a_full_one(self) -> None:
        self.change("demo/scripts/tool.py", "A = 2\n")
        run(args(self.root, test_cmd="no-such-program-xyz"))
        self.assertTrue(self.due()["due"])

    def test_a_record_that_cannot_be_written_keeps_the_report(self) -> None:
        self.change("demo/scripts/tool.py", "A = 2\n")
        write(self.root, ".diagnostics", "a file, not a folder\n")
        code, out, err = run(args(self.root, test_cmd=FULL))
        self.assertIn("findings", json.loads(out))
        self.assertIn("not recorded", err)
        self.assertIn(code, (0, 1))

    def test_due_refuses_a_branch_or_base_it_would_ignore(self) -> None:
        for extra in ({"branch": "main"}, {"base": "main"}):
            self.assertEqual(run(args(self.root, due=True, **extra))[0], 2)

    def test_an_audit_of_another_ref_or_base_is_not_recorded(self) -> None:
        self.change("demo/scripts/tool.py", "A = 2\n")
        run(args(self.root, branch="main", test_cmd=FULL))
        run(args(self.root, base="HEAD~1", test_cmd=FULL))
        self.assertTrue(self.due()["due"])

    def test_a_rewritten_commit_with_the_same_content_stays_audited(self) -> None:
        old = self.change("demo/scripts/tool.py", "A = 2\n")
        run(args(self.root, test_cmd=FULL))
        git(self.root, "commit", "-q", "--amend", "-m", "reworded")
        self.assertNotEqual(git(self.root, "rev-parse", "HEAD"), old)
        self.assertFalse(self.due()["due"])

    def test_uncommitted_code_counts_and_each_branch_has_its_own_record(self) -> None:
        self.change("demo/scripts/tool.py", "A = 2\n")
        run(args(self.root, test_cmd=FULL))
        write(self.root, "demo/scripts/tool.py", "A = 4\n")
        self.assertTrue(self.due()["due"])
        git(self.root, "checkout", "-q", "--", ".")
        git(self.root, "checkout", "-q", "-b", "second")
        self.assertTrue(self.due()["due"])

    def test_text_output_and_damaged_record(self) -> None:
        self.change("demo/scripts/tool.py", "A = 2\n")
        path = self.root / regress_record.RECORD
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{broken", encoding="utf-8")
        _, out, _ = run(args(self.root, due=True, json=False))
        self.assertTrue(out.startswith("due:"), out)
        self.assertIn("demo/scripts/tool.py", out)
        run(args(self.root, test_cmd=FULL))
        _, out, _ = run(args(self.root, due=True, json=False))
        self.assertTrue(out.startswith("not due:"), out)


if __name__ == "__main__":
    unittest.main()
