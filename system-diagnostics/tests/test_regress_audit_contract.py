#!/usr/bin/env python3
"""SKILL.md contract diff findings (``regress_checks.contract_diff``)."""

import unittest

from _regress_fixtures import RepoCase, commit, needs_git, write
import regress_checks as rc
import regress_profile as rp

BASE_MD = "---\nname: s\ndescription: first\n---\n# S\n## Gate One\ntext `tool.py run` ok\n[ref](./references/a.md)\n"


@needs_git
class TestContract(RepoCase):
    def audit(self, head_md: str, extra: dict[str, str] | None = None) -> list[dict]:
        write(self.root, "s/SKILL.md", BASE_MD)
        write(self.root, "s/references/a.md", "a\n")
        write(self.root, "s/scripts/tool.py", 'sub.add_parser("run")\n')
        base = commit(self.root)
        write(self.root, "s/SKILL.md", head_md)
        for rel, text in (extra or {}).items():
            write(self.root, rel, text)
        head = commit(self.root)
        return rc.contract_diff(self.root, base, head, ["s"], "skills", rp.list_files(self.root, head))

    def kinds(self, found: list[dict]) -> set[str]:
        return {f["kind"] for f in found}

    def test_unchanged_contract_has_no_findings(self) -> None:
        self.assertEqual(self.audit(BASE_MD + "\nextra\n"), [])

    def test_removed_gate_has_line_at_base(self) -> None:
        found = self.audit(BASE_MD.replace("## Gate One\n", ""))
        gate = next(f for f in found if f["kind"] == "removed-gate")
        self.assertEqual((gate["evidence"]["line"], gate["severity"]), (6, "high"))

    def test_dead_link(self) -> None:
        self.assertIn("dead-link", self.kinds(self.audit(BASE_MD.replace("a.md", "gone.md"))))

    def test_missing_subcommand(self) -> None:
        found = self.audit(BASE_MD, {"s/scripts/tool.py": "pass\n"})
        self.assertIn("missing-subcommand", self.kinds(found))

    def test_description_drift_is_info(self) -> None:
        found = self.audit(BASE_MD.replace("description: first", "description: second"))
        self.assertEqual([(f["kind"], f["severity"]) for f in found], [("description-drift", "info")])

    def test_fenced_hash_comments_ignored_as_headings(self) -> None:
        fenced = BASE_MD + "```bash\n# 1. setup comment\n```\n~~~sh\n## 2. tilde comment\n~~~\n"
        self.assertNotIn("# 1. setup comment", rc._headings(fenced))
        self.assertNotIn("1. setup comment", rc._headings(fenced))
        self.assertNotIn("2. tilde comment", rc._headings(fenced))
        write(self.root, "s/SKILL.md", fenced)
        write(self.root, "s/references/a.md", "a\n")
        write(self.root, "s/scripts/tool.py", 'sub.add_parser("run")\n')
        base = commit(self.root)
        write(self.root, "s/SKILL.md", BASE_MD)
        head = commit(self.root)
        found = rc.contract_diff(self.root, base, head, ["s"], "skills", rp.list_files(self.root, head))
        self.assertEqual([f for f in found if f["kind"] == "removed-gate"], [])


if __name__ == "__main__":
    unittest.main()
