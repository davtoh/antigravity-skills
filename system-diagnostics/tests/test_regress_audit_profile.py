#!/usr/bin/env python3
"""Profile detection, changed units, generic-profile N/A rows (``regress_profile`` / ``regress_checks``)."""

import unittest

from _regress_fixtures import RepoCase, commit, needs_git, write
import regress_checks as rc
import regress_profile as rp


@needs_git
class TestProfile(RepoCase):
    def test_skills_profile_and_subfolder(self) -> None:
        write(self.root, "skills/alpha/SKILL.md", "---\ndescription: a\n---\n# Alpha\n")
        write(self.root, "tools/other/SKILL.md", "# ignored when skills/ exists\n")
        sha = commit(self.root)
        prof = rp.detect_profile([], rp.list_files(self.root, sha))
        self.assertEqual((prof["profile"], prof["skills"]), ("skills", ["skills/alpha"]))

    def test_generic_profile_when_no_skill_md(self) -> None:
        write(self.root, "src/a.py", "x = 1\n")
        sha = commit(self.root)
        self.assertEqual(rp.detect_profile(rp.list_files(self.root, sha), rp.list_files(self.root, sha))["profile"], "generic")

    def test_skill_added_and_removed_between_refs(self) -> None:
        write(self.root, "old/SKILL.md", "# old\n")
        base = commit(self.root)
        (self.root / "old" / "SKILL.md").unlink()
        write(self.root, "new/SKILL.md", "# new\n")
        head = commit(self.root)
        prof = rp.detect_profile(rp.list_files(self.root, base), rp.list_files(self.root, head))
        self.assertEqual((prof["skills_added"], prof["skills_removed"]), (["new"], ["old"]))

    def test_changed_units_per_skill(self) -> None:
        write(self.root, "s/SKILL.md", "# s\n")
        write(self.root, "s/a.py", "1\n")
        write(self.root, "README.md", "r\n")
        base = commit(self.root)
        write(self.root, "s/a.py", "2\n")
        write(self.root, "s/b.py", "1\n")
        (self.root / "README.md").unlink()
        head = commit(self.root)
        units = rp.changed_units(self.root, base, head, ["s"])
        self.assertEqual(units["s"], {"added": ["s/b.py"], "removed": [], "modified": ["s/a.py"]})
        self.assertEqual(units["(repo)"]["removed"], ["README.md"])

    def test_generic_profile_checks_are_not_applicable(self) -> None:
        out = rc.eval_parity(self.root, "a", "b", [], "generic", {}) + rc.contract_diff(self.root, "a", "b", [], "generic", [])
        self.assertTrue(out and all(f["status"] == "N/A" and f["reason"] for f in out))


if __name__ == "__main__":
    unittest.main()
