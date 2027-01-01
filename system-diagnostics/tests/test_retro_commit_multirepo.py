"""Tests for multi-repo commit checks and sibling-repo ``_resolve_git_root()`` resolution."""

import argparse
import contextlib
import io
import json
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent / "scripts", HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import retro_commit_check as rc  # noqa: E402
import transcript_list as tl  # noqa: E402
from _claude_fixtures import rec, session, text, use  # noqa: E402
from test_retro_commit_check import _Repo  # noqa: E402
from test_transcript_router import _Base  # noqa: E402

SID = "12345678-1111-2222-3333-444444444444"


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestMultiRepoCommitCheck(_Base):
    def setUp(self) -> None:
        super().setUp()
        self.parent = self.brain.parent / "cfg_multi"
        self.skills = _Repo(self.parent / "skills")
        self.rules = _Repo(self.parent / "rules")
        self.sha_skills = self.skills.commit("feat: skills\n\n- tool.py (M)", {"tool.py": "1\n"})
        self.sha_rules = self.rules.commit("feat: rules\n\n- policy.md (M)", {"policy.md": "1\n"})

    def _run_audit(self, *extra_repos: str, as_json: bool = True, workspace: Path | None = None) -> tuple[int, str, str]:
        ns = argparse.Namespace(
            brain_dir=str(self.brain),
            claude_dir=str(self.claude),
            cids=[SID],
            latest=None,
            json=as_json,
            vendor="claude",
            workspace=None,
            repos=list(extra_repos) if extra_repos else None,
        )
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tl.run_cli(ns, self.brain, workspace or self.parent)
        return code, out.getvalue(), err.getvalue()

    def test_resolve_git_root_prefers_skills_with_sibling_repos(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            resolved = tl._resolve_git_root(self.parent)
        self.assertEqual(resolved, self.skills.root)
        self.assertIn("not a git repo", err.getvalue())

    def test_resolve_git_root_without_skills_leaves_multi_child_parent_alone(self) -> None:
        other_parent = self.brain.parent / "no_skills_parent"
        _Repo(other_parent / "alpha")
        _Repo(other_parent / "beta")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            resolved = tl._resolve_git_root(other_parent)
        self.assertEqual(resolved, other_parent)
        self.assertEqual(err.getvalue(), "")

    def test_cli_repos_checks_multiple_repos_and_deduplicates(self) -> None:
        first = rec("user", text("go"), ts="2026-11-20T10:00:00Z")
        first["cwd"] = str(self.parent)
        session(self.claude, SID, [
            first,
            rec("assistant", use("t1", "Edit", file_path=str(self.skills.root / "tool.py")), ts="2026-11-20T10:00:00Z"),
            rec("assistant", use("t2", "Edit", file_path=str(self.rules.root / "policy.md")), ts="2026-11-20T10:01:00Z"),
        ])
        code, out_json, _ = self._run_audit("skills", str(self.rules.root), "skills", as_json=True)
        self.assertEqual(code, 0)
        row = json.loads(out_json)[0]
        check = row["commit_check"]
        self.assertEqual(check["checked"], 2)
        by_repo = {f["repo"]: f["sha"] for f in check["findings"]}
        self.assertEqual(by_repo, {"skills": self.sha_skills, "rules": self.sha_rules})

        _, out_md, _ = self._run_audit("skills", "rules", as_json=False)
        self.assertIn(f"[skills] {self.sha_skills} file-list-body", out_md)
        self.assertIn(f"[rules] {self.sha_rules} file-list-body", out_md)

    def test_attach_repos_empty_is_noop_and_single_repo_omits_repo_key(self) -> None:
        first = rec("user", text("go"), ts="2026-11-20T10:00:00Z")
        first["cwd"] = str(self.skills.root)
        session(self.claude, SID, [first, rec("assistant", use("t1", "Bash", command="ls"), ts="2026-11-20T10:00:00Z")])

        empty_rows = [{"cid": SID, "vendor": "claude", "session_id": SID}]
        rc.attach(empty_rows, self.parent, self.brain, self.claude, repos=[])
        self.assertNotIn("commit_check", empty_rows[0])

        single_rows = [{"cid": SID, "vendor": "claude", "session_id": SID}]
        rc.attach(single_rows, self.skills.root, self.brain, self.claude)
        self.assertEqual(single_rows[0]["commit_check"]["checked"], 1)
        self.assertNotIn("repo", single_rows[0]["commit_check"]["findings"][0])


if __name__ == "__main__":
    unittest.main()
