"""Unit tests for retro_12sess_1220 guards: slug suffix, path dedup, debug-retro warning, milestone size."""

import argparse
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

_FA_SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
_SD_SCRIPTS = Path(__file__).resolve().parents[2] / "system-diagnostics" / "scripts"
for _p in (str(_FA_SCRIPTS), str(_SD_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import plan_commit_hint as pch  # noqa: E402
import plan_commit_resolve as pcr  # noqa: E402
import plan_engine  # noqa: E402


class TestCommitSlugAndSubjectDedup(unittest.TestCase):
    def test_commit_resolve_uses_removesuffix_for_mid_string_plan(self) -> None:
        self.assertTrue(pcr._is_advance_subject("feat(my-plan-v2): [M1/2] normalize", "my_plan_v2_plan", 1))
        self.assertFalse(pcr._is_advance_subject("feat(my-v2): [M1/2] over-stripped", "my_plan_v2_plan", 1))
        with patch.object(pcr, "_git", return_value=(0, "abc1234\tfeat(my-plan-v2): [M2/3] ship\n")):
            self.assertEqual(pcr.find_by_subject(Path("."), "my_plan_v2_plan", 2), "abc1234")

    def test_commit_suggestion_dedupes_repeated_path_tokens(self) -> None:
        ps = {"slug": "demo_plan", "total_milestones": 2, "milestones": [{"index": 1, "title": "Update apps/alpha.py & apps/beta.py"}]}
        self.assertEqual(
            pch.build_commit_suggestion(ps, 1, changed_files=["apps/alpha.py", "apps/beta.py"]),
            'git commit -m "feat(demo): [M1/2] update"',
        )
        ps_plain = {"slug": "demo_plan", "total_milestones": 2, "milestones": [{"index": 2, "title": "Tidy apps/sub and apps/sub"}]}
        self.assertEqual(
            pch.build_commit_suggestion(ps_plain, 2, changed_files=None),
            'git commit -m "feat(demo): [M2/2] tidy apps/sub"',
        )


@unittest.skipUnless(shutil.which("git"), "git not available")
class TestCommitHintDebugRetroWarning(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root = base / "repo"
        self.root.mkdir()
        self.brain = base / "brain"
        self.cid = "dbg-sess-1111"
        log = self.brain / self.cid / ".system_generated" / "logs" / "transcript.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text(json.dumps({"type": "USER_INPUT", "content": "<USER_REQUEST>\n/app-debugger fix crash\n</USER_REQUEST>"}) + "\n", encoding="utf-8")
        self._git("init", "-q")
        self._git("config", "user.email", "t@example.invalid")
        self._git("config", "user.name", "t")
        self._git("config", "commit.gpgsign", "false")
        (self.root / "app.py").write_text("x = 1\n", encoding="utf-8")
        self._git("add", "app.py")
        self._git("commit", "-q", "-m", "chore: base")
        (self.root / "app.py").write_text("x = 2\n", encoding="utf-8")

    def _git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def _invoke(self, title: str = "fix crash", as_json: bool = False, **kw: object) -> tuple[int, str, str]:
        import commit_hint as ch
        ns = argparse.Namespace(root=str(self.root), plan=None, title=title, verify="pytest", json=as_json, no_regress=True, **kw)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = ch.cmd_commit_hint(ns)
        return rc, out.getvalue(), err.getvalue()

    def test_warns_for_unplanned_bugfix_and_explicit_debug(self) -> None:
        with patch.dict(os.environ, {"ANTIGRAVITY_CONVERSATION_ID": "", "AGY_CONVERSATION_ID": "", "CLAUDE_CODE_SESSION_ID": ""}):
            rc, _out, err = self._invoke(as_json=False)
            self.assertEqual(rc, 0)
            self.assertIn("WARNING (debug-retro missing)", err)
            rc_j, out_j, _err_j = self._invoke(as_json=True)
            self.assertEqual(rc_j, 0)
            self.assertIn("debug_retro_warning", json.loads(out_j))
            rc_d, _out_d, err_d = self._invoke(title="update logic", debug=True)
            self.assertEqual(rc_d, 0)
            self.assertIn("WARNING (debug-retro missing)", err_d)

    def test_warns_for_active_debug_env_and_stale_retro_then_clears(self) -> None:
        import debug_retro as dr
        with patch.dict(os.environ, {"ANTIGRAVITY_CONVERSATION_ID": "", "AGY_CONVERSATION_ID": self.cid, "AGY_BRAIN_DIR": str(self.brain), "CLAUDE_CODE_SESSION_ID": ""}):
            rc_e, out_e, _err_e = self._invoke(title="update logic", as_json=True)
            self.assertEqual(rc_e, 0)
            self.assertIn("debug_retro_warning", json.loads(out_e))
        retro_p = dr.record_debug_retro(self.root, "old bug", "old cause", status="verified")
        old_ts = retro_p.stat().st_mtime - 99999
        os.utime(retro_p, (old_ts, old_ts))
        with patch.dict(os.environ, {"ANTIGRAVITY_CONVERSATION_ID": "", "AGY_CONVERSATION_ID": "", "CLAUDE_CODE_SESSION_ID": ""}):
            self.assertIn("WARNING (debug-retro missing)", self._invoke()[2])
        dr.record_debug_retro(self.root, "crash", "null guard", status="verified")
        with patch.dict(os.environ, {"ANTIGRAVITY_CONVERSATION_ID": "", "AGY_CONVERSATION_ID": self.cid, "AGY_BRAIN_DIR": str(self.brain), "CLAUDE_CODE_SESSION_ID": ""}):
            rc_ok, out_ok, err_ok = self._invoke()
            self.assertEqual(rc_ok, 0)
            self.assertNotIn("WARNING (debug-retro missing)", err_ok)
            self.assertIn("fix(repo): fix crash", out_ok)


class TestInitMilestoneSizeWarning(unittest.TestCase):
    def _init_plan(self, root: Path, name: str, heading: str, tasks: list[str]) -> str:
        path = root / ".TODO" / f"{name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {name}\n\nTests: `pytest tests/`\n\n## Milestone 1: {heading}\n" + "\n".join(tasks) + "\n", encoding="utf-8")
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(plan_engine.main(["init", str(path)], root=root), 0)
        return buf.getvalue()

    def test_warns_non_blocking_for_over_three_modules_flat_and_wrapped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            flat = ["- [ ] **auth/login.py**: a", "- [ ] **billing/invoice.py**: b", "- [ ] **search/index.py**: c", "- [ ] **reports/export.py**: d"]
            wrapped = ["- [ ] **apps/auth/a.py**: a", "- [ ] **apps/billing/b.py**: b", "- [ ] **apps/search/c.py**: c", "- [ ] **apps/reports/d.py**: d"]
            self.assertIn("GRANULARITY WARNING (MILESTONE SIZE)", self._init_plan(root, "big_m_plan", "Everything", flat))
            self.assertIn("GRANULARITY WARNING (MILESTONE SIZE)", self._init_plan(root, "wrapped_m_plan", "Across apps", wrapped))

    def test_quiet_for_three_modules_plus_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            small = ["- [ ] **auth/login.py**: a", "- [ ] **billing/invoice.py**: b", "- [ ] **search/index.py**: c", "- [ ] **tests/test_auth.py**: t"]
            self.assertNotIn("GRANULARITY WARNING (MILESTONE SIZE)", self._init_plan(root, "small_m_plan", "Focused", small))


if __name__ == "__main__":
    unittest.main()
