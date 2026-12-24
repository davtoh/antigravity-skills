"""Tests for Gemini commit-check scoping: stringified JSON tool args and non-git parent skills/ cwd."""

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

import transcript_list as tl  # noqa: E402
from test_retro_commit_check import _Repo  # noqa: E402
from test_transcript_router import _Base  # noqa: E402


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestGeminiCommitScope(_Base):
    def setUp(self) -> None:
        super().setUp()
        self.parent = self.brain.parent / "cfg_gem"
        self.skills_repo = _Repo(self.parent / "skills")
        self.sha = self.skills_repo.commit("feat: child\n\n- tool.py (M)", {"tool.py": "1\n"})

    def _run_gemini(self, cid: str, steps: list[dict]) -> tuple[int, dict]:
        log = self.brain / cid / ".system_generated" / "logs" / "transcript.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("\n".join(json.dumps(s) for s in steps) + "\n", encoding="utf-8")
        ns = argparse.Namespace(
            brain_dir=str(self.brain), claude_dir=str(self.claude), cids=[cid],
            latest=None, json=True, vendor="gemini", workspace=None,
        )
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tl.run_cli(ns, self.brain, self.parent)
        return code, json.loads(out.getvalue())[0]

    def _meta(self, extra: str = "") -> dict:
        body = f"Command Working Directory: {self.parent}{extra}"
        return {"type": "USER_INPUT", "timestamp": "2026-11-20T10:00:00Z", "content": f"<ADDITIONAL_METADATA>\n{body}\n</ADDITIONAL_METADATA>"}

    def test_stringified_json_args_under_parent_skills_cwd(self) -> None:
        abs_edit = str(self.skills_repo.root / "tool.py")
        code, row = self._run_gemini("eeee1111-2222-3333-4444-555555555555", [
            self._meta(),
            {"type": "PLANNER_RESPONSE", "timestamp": "2026-11-20T10:00:00Z", "tool_calls": [
                {"name": "edit_file", "args": json.dumps({"Path": abs_edit})},
            ]},
        ])
        self.assertEqual(code, 0)
        self.assertEqual((row["commit_check"]["checked"], row["commit_check"]["findings"][0]["sha"]), (1, self.sha))

    def test_relative_skills_edit_from_parent_cwd(self) -> None:
        _, row = self._run_gemini("ffff1111-2222-3333-4444-555555555555", [
            self._meta(f"\nedit {self.skills_repo.root.as_posix()}/tool.py"),
            {"type": "PLANNER_RESPONSE", "timestamp": "2026-11-20T10:00:00Z", "tool_calls": [
                {"name": "edit_file", "args": {"Path": json.dumps("skills/tool.py")}},
            ]},
        ])
        self.assertEqual((row["commit_check"]["checked"], row["commit_check"]["findings"][0]["sha"]), (1, self.sha))

    def test_sibling_app_edit_reading_skill_doc_does_not_claim_skills_commit(self) -> None:
        _, row = self._run_gemini("99991111-2222-3333-4444-555555555555", [
            self._meta(),
            {"type": "PLANNER_RESPONSE", "timestamp": "2026-11-20T10:00:00Z", "tool_calls": [
                {"name": "read_file", "args": {"Path": f"{self.skills_repo.root.as_posix()}/frontier-architect/SKILL.md"}},
                {"name": "edit_file", "args": json.dumps({"Path": str(self.parent / "other_app" / "app.py")})},
            ]},
        ])
        self.assertNotIn("commit_check", row)


if __name__ == "__main__":
    unittest.main()
