"""``advance`` and ``init`` print the ``commit-hint`` agent layout and store the message, so ``--commit <id>`` reuses it.

Real temp git repos; ``commit-hint`` runs through the repo's own ``system-diagnostics/scripts/diagnose.py``.
"""

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import plan_engine  # noqa: E402

DIAG = SCRIPTS_DIR.parents[1] / "system-diagnostics" / "scripts"
PLAN = ("# Demo Plan\n\nTests: `pytest tests/`\n\n### Milestone 1: Initial Slice\n- [ ] Task 1.1\n\n"
        "### Milestone 2: Second Slice\n- [ ] Task 2.1\n\n```bash\n.venv/bin/python -m unittest discover tests\n```\n")
ID_RE = re.compile(r"^commit: (?:diagnose\.py )?commit-hint --commit ([0-9a-f]{12})$", re.M)
ENV = {"CLAUDE_CODE_SESSION_ID": "", "AGY_CONVERSATION_ID": "", "FRONTIER_NO_PORT_PROBE": "1", "FRONTIER_PRIVATE_TERMS": ""}


@unittest.skipUnless(shutil.which("git") and (DIAG / "commit_apply.py").is_file(), "needs git and system-diagnostics")
class CommitBlock(unittest.TestCase):
    def setUp(self) -> None:
        env = mock.patch.dict(os.environ, ENV)
        env.start()
        self.addCleanup(env.stop)
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root, True)
        self._git("init", "-q")
        (self.root / "src").mkdir()
        (self.root / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
        (self.root / ".gitignore").write_text(".frontier/\n", encoding="utf-8")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "base")

    def _git(self, *args: str) -> str:
        return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.test", *args], cwd=self.root,
                              check=True, capture_output=True, text=True, encoding="utf-8").stdout

    def _engine(self, *args: str) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(plan_engine.main(list(args), root=self.root), 0)
        return out.getvalue()

    def _hint(self, *args: str) -> subprocess.CompletedProcess:
        env = {**os.environ, "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.test",
               "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.test"}
        return subprocess.run([sys.executable, str(DIAG / "diagnose.py"), "commit-hint", "--root", str(self.root),
                               "--for", "agent", "--no-regress", *args], capture_output=True, text=True,
                              encoding="utf-8", env=env, check=False)

    def _stored(self) -> dict:
        return json.loads((self.root / ".frontier" / "last_commit.json").read_text(encoding="utf-8"))

    def _advance_m1(self) -> tuple[str, str]:
        (self.root / ".TODO").mkdir()
        (self.root / ".TODO" / "demo.md").write_text(PLAN, encoding="utf-8")
        self._engine("init", "demo")
        (self.root / "src" / "app.py").write_text("x = 2\n", encoding="utf-8")
        out = self._engine("advance", "demo", "--milestone", "1")
        found = ID_RE.search(out)
        self.assertIsNotNone(found, out)
        return out, found.group(1)

    def test_init_names_the_new_plan_and_stores_its_id(self) -> None:
        (self.root / ".TODO").mkdir()
        (self.root / ".TODO" / "demo.md").write_text(PLAN, encoding="utf-8")
        out = self._engine("init", "demo")
        self.assertIn("\ndocs(demo): register demo Plan\n", out)
        self.assertIn("files: 1 (1 new: .TODO/demo.md)", out)
        self.assertEqual(ID_RE.search(out).group(1), self._stored()["id"])
        self.assertNotIn("<<'EOF'", out)

    def test_advance_layout_stores_id_and_commit_reuses_the_message(self) -> None:
        out, commit_id = self._advance_m1()
        tail = out[out.rfind("[plan_engine] Suggested Commit ("):]
        self.assertIn("\nfeat(demo): [M1/2] initial Slice\n", tail)
        self.assertRegex(tail, r"\nfiles: \d+ \(1 new: \.TODO/demo\.md\)\n")
        for gone in ("PASTE VERBATIM", "<<'EOF'", "git commit -F", "git add"):
            self.assertNotIn(gone, out)
        stored = self._stored()
        self.assertEqual((stored["id"], stored["source"]), (commit_id, "plan_engine"))
        self.assertTrue(stored["message"].endswith("\nPlan-Milestone: demo#1"))
        res = self._hint("--commit", commit_id, "--trailer", "Co-Authored-By: Bot <bot@example.test>")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        body = self._git("log", "-1", "--format=%B").strip()
        self.assertEqual(body, stored["message"] + "\nCo-Authored-By: Bot <bot@example.test>")
        self.assertEqual(self._git("status", "--porcelain", "--", "src", ".TODO").strip(), "")

    def test_stale_id_and_plain_commit_hint_keep_the_advance_message(self) -> None:
        _out, old_id = self._advance_m1()
        message = self._stored()["message"]
        (self.root / ".TODO" / "ledger").mkdir(exist_ok=True)
        (self.root / ".TODO" / "ledger" / "demo.json").write_text("{\"retro\": 1}\n", encoding="utf-8")  # as a retrospective does
        res = self._hint("--commit", old_id)
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertIn(message, res.stdout)
        new_id = ID_RE.search(res.stdout).group(1)
        self.assertNotEqual(new_id, old_id)
        plain = self._hint()
        self.assertEqual(plain.returncode, 0, plain.stdout + plain.stderr)
        self.assertTrue(plain.stdout.startswith(message + "\n\nfiles: "), plain.stdout)
        self.assertEqual(self._hint("--commit", ID_RE.search(plain.stdout).group(1)).returncode, 0)
        self.assertIn("Plan-Milestone: demo#1", self._git("log", "-1", "--format=%B"))

    def test_after_a_commit_the_message_is_no_longer_reused(self) -> None:
        _out, commit_id = self._advance_m1()
        self.assertEqual(self._hint("--commit", commit_id).returncode, 0)
        (self.root / "src" / "app.py").write_text("x = 3\n", encoding="utf-8")
        res = self._hint()
        self.assertNotIn("Plan-Milestone", res.stdout)
        self.assertNotIn("[M1/2]", res.stdout)


if __name__ == "__main__":
    unittest.main()
