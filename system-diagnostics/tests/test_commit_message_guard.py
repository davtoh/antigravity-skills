#!/usr/bin/env python3
"""``regress-audit`` flags an unpushed commit whose message holds the ``git commit -F`` / ``<<'EOF'`` wrapper."""

import shutil
import unittest

from _regress_fixtures import RepoCase, commit, git, make_repo, needs_git, write
from test_regress_audit_uncommitted import audit
import commit_message_guard as guard

WRAPPED = "git commit -F - <<'EOF'\nfeat(x): add a\n\nVerification: not run\nEOF"


class TestHasWrapper(unittest.TestCase):
    def test_wrapper_forms_are_found(self) -> None:
        for text in (WRAPPED, "feat: x\n\ngit commit -F msg.txt", "feat: x\n<<\"EOF\"", "feat: x\n<<EOF"):
            self.assertTrue(guard.has_wrapper(text), text)

    def test_plain_messages_pass(self) -> None:
        for text in ("feat(x): add a\n\nVerification: not run", "docs: explain EOF handling", "fix: commit -F flag parsing"):
            self.assertFalse(guard.has_wrapper(text), text)


@needs_git
class TestUnpushedOnly(RepoCase):
    def setUp(self) -> None:
        super().setUp()
        write(self.root, "a.py", "x = 1\n")
        commit(self.root)
        git(self.root, "checkout", "-q", "-b", "feat")

    def _ids(self, **kw) -> list[str]:
        return [f["id"] for f in audit(self.root, **kw)[1]["findings"] if f["check"] == guard.CHECK]

    def test_wrapped_commit_is_a_high_finding_with_its_origin(self) -> None:
        write(self.root, "b.py", "y = 2\n")
        sha = commit(self.root, WRAPPED)
        code, report = audit(self.root, uncommitted=False)
        [item] = [f for f in report["findings"] if f["check"] == guard.CHECK]
        self.assertEqual((code, item["severity"], item["introduced_by"]["sha"]), (1, "high", sha))
        self.assertIn("git commit --amend", item["detail"])

    def test_uncommitted_mode_still_sees_it(self) -> None:
        commit(self.root, WRAPPED)
        write(self.root, "c.py", "z = 3\n")
        self.assertEqual(len(self._ids()), 1)

    def test_clean_message_gives_no_finding(self) -> None:
        commit(self.root, "feat(x): add b")
        self.assertEqual(self._ids(uncommitted=False), [])

    def test_pushed_commit_is_not_flagged(self) -> None:
        remote = make_repo()
        self.addCleanup(shutil.rmtree, remote, True)
        commit(self.root, WRAPPED)
        git(self.root, "remote", "add", "origin", str(remote))
        git(self.root, "push", "-q", "origin", "feat")
        self.assertEqual(self._ids(uncommitted=False), [])

    def test_id_survives_a_new_sha(self) -> None:
        commit(self.root, WRAPPED)
        first = self._ids(uncommitted=False)
        git(self.root, "commit", "-q", "--amend", "--allow-empty", "--no-edit", "--date", "2001-01-01T00:00:00Z")
        self.assertEqual(self._ids(uncommitted=False), first)


if __name__ == "__main__":
    unittest.main()
